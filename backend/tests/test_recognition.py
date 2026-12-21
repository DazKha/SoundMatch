from __future__ import annotations

import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app.audio import SAMPLE_RATE, decode_audio
from app.fingerprint import FFT_SIZE, HOP_SIZE, make_fingerprints
from app.library import DB_PATH, list_tracks, recognize_samples


def prepared_tracks():
    tracks = list_tracks(db_path=DB_PATH, collection="generated")
    if len(tracks) < 10:
        pytest.skip("Run python scripts/prepare_library.py before the real-audio integration tests")
    return tracks


@pytest.mark.parametrize("seed", range(10))
def test_random_unaligned_real_music_excerpt_ranks_correct_track(seed: int):
    tracks = prepared_tracks()
    track = tracks[seed]
    samples = decode_audio(track["audio_path"])
    randomizer = random.Random(529_000 + seed)
    duration = 5.0
    start = randomizer.uniform(0.4, samples.size / SAMPLE_RATE - duration - 0.4)
    start_sample = round(start * SAMPLE_RATE)
    # Avoid query starts deliberately aligned to the STFT frame hop.
    assert start_sample % HOP_SIZE != 0
    result = recognize_samples(samples[start_sample : start_sample + round(duration * SAMPLE_RATE)])
    assert result["candidates"], result
    best = result["candidates"][0]
    assert best["track"]["id"] == track["id"]
    offsets = [item["offset_seconds"] for item in best["offset_alternatives"]]
    assert min(abs(offset - start) for offset in offsets) < 0.4


def test_silence_is_rejected():
    result = recognize_samples(np.zeros(5 * SAMPLE_RATE, dtype=np.float32))
    assert not result["matched"]


def test_environmental_noise_like_audio_is_rejected():
    rng = np.random.default_rng(232)
    n = 6 * SAMPLE_RATE
    white = rng.normal(0, 0.12, n)
    brown = np.cumsum(white)
    brown = brown / max(float(np.max(np.abs(brown))), 1e-9) * 0.45
    time_axis = np.arange(n) / SAMPLE_RATE
    hum = 0.25 * np.sin(2 * np.pi * 60 * time_axis) + 0.1 * np.sin(2 * np.pi * 120 * time_axis)
    result = recognize_samples((white * 0.45 + brown * 0.35 + hum).astype(np.float32))
    assert not result["matched"]


def test_held_out_music_track_is_rejected():
    path = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "rock_intense_10405.mp3"
    if not path.exists():
        pytest.skip("Run python scripts/prepare_library.py to download the separately held-out song")
    samples = decode_audio(path)
    result = recognize_samples(samples[round(7.13 * SAMPLE_RATE) : round(13.13 * SAMPLE_RATE)])
    assert not result["matched"], result


def test_speech_is_rejected_when_local_text_to_speech_is_available(tmp_path: Path):
    say = shutil.which("say")
    if not say:
        pytest.skip("macOS `say` is unavailable; use a local recorded speech sample for this check")
    speech = tmp_path / "speech.aiff"
    subprocess.run([say, "-o", str(speech), "The microphone is recording a spoken sentence."], check=True)
    result = recognize_samples(decode_audio(speech))
    assert not result["matched"], result


def test_fingerprints_are_deterministic_for_unaligned_window():
    t = np.arange(6 * SAMPLE_RATE, dtype=np.float32) / SAMPLE_RATE
    music_like = (0.35 * np.sin(2 * np.pi * 440 * t) + 0.2 * np.sin(2 * np.pi * 659.25 * t)
                  + 0.1 * np.sin(2 * np.pi * 880 * t) * (1 + 0.3 * np.sin(2 * np.pi * 2 * t)))
    clip = music_like[round(0.173 * SAMPLE_RATE) : round(5.173 * SAMPLE_RATE)]
    first, _ = make_fingerprints(clip)
    second, _ = make_fingerprints(clip.copy())
    assert [f.key for f in first] == [f.key for f in second]
    assert len(first) > 50
    assert FFT_SIZE == 2048
