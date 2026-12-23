from __future__ import annotations

import random
import sqlite3
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app.audio import SAMPLE_RATE, decode_audio
from app.fingerprint import FFT_SIZE, HOP_SIZE, Fingerprint, make_fingerprints
from app.library import DB_PATH, connect, initialize, list_tracks, match_fingerprints, recognize_samples


def prepared_tracks():
    tracks = list_tracks(db_path=DB_PATH, collection="local")
    if len(tracks) < 10:
        pytest.skip("Run scripts/prepare_playlist.py with the playlist folder before real-audio tests")
    return tracks


@pytest.mark.parametrize("seed", range(10))
def test_random_unaligned_music_excerpt_contains_correct_candidate_and_offset(seed: int):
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
    # Check the source song's fingerprint evidence even when a similar song wins top-1.
    # Top-1 recognition accuracy is measured separately by the playlist benchmark.
    candidate = next((item for item in result["candidates"] if item["track"]["id"] == track["id"]), None)
    assert candidate is not None, result
    assert candidate["distinct_query_fingerprints"] <= result["query_fingerprints"]
    assert candidate["coverage"] == candidate["distinct_query_fingerprints"] / result["query_fingerprints"]
    assert candidate["vote_coverage"] >= candidate["coverage"]
    assert all(cluster["distinct_query_fingerprints"] <= cluster["votes"]
               for cluster in candidate["offset_histogram"])
    offsets = [item["offset_seconds"] for item in candidate["offset_alternatives"]]
    assert min(abs(offset - start) for offset in offsets) < 0.4


def test_silence_is_rejected():
    result = recognize_samples(np.zeros(5 * SAMPLE_RATE, dtype=np.float32))
    assert not result["matched"]


def test_candidate_ranking_prefers_distinct_support_over_duplicate_votes(tmp_path: Path):
    database = tmp_path / "support-ranking.sqlite3"
    initialize(database)
    with connect(database) as db:
        for track_id in ("duplicate-votes", "distinct-support"):
            db.execute(
                "INSERT INTO tracks(id,title,artist,audio_path,audio_sha256,duration_seconds) "
                "VALUES(?,?,?,?,?,?)",
                (track_id, track_id, "test", "missing-audio", f"sha-{track_id}", 20),
            )
        query = [Fingerprint(100 + index, float(index), 0, 0, 0) for index in range(4)]
        rows = []
        for fingerprint in query[:2]:
            rows.extend((fingerprint.key, "duplicate-votes", fingerprint.time_seconds + 10)
                        for _ in range(4))
        rows.extend((fingerprint.key, "distinct-support", fingerprint.time_seconds + 10)
                    for fingerprint in query)
        db.executemany(
            "INSERT INTO fingerprints(fingerprint_hash,track_id,anchor_time) VALUES(?,?,?)", rows
        )

    result = match_fingerprints(query, database, min_votes=0, min_coverage=0, min_margin=0)

    assert result["candidates"][0]["track"]["id"] == "distinct-support"
    assert result["candidates"][0]["votes"] == 4
    assert result["candidates"][0]["distinct_query_fingerprints"] == 4
    assert result["margin"] == 0.5
    assert result["candidates"][1]["votes"] == 8
    assert result["candidates"][1]["distinct_query_fingerprints"] == 2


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


def test_held_out_playlist_track_is_rejected(tmp_path: Path):
    tracks = prepared_tracks()
    track = tracks[-1]
    database = tmp_path / "holdout.sqlite3"
    with sqlite3.connect(DB_PATH) as source, sqlite3.connect(database) as target:
        source.backup(target)
    with sqlite3.connect(database) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM tracks WHERE id=?", (track["id"],))
        db.commit()
    samples = decode_audio(track["audio_path"])
    start = max(0, min(13, int(samples.size / SAMPLE_RATE - 7)))
    result = recognize_samples(samples[round(start * SAMPLE_RATE) : round((start + 6) * SAMPLE_RATE)], database)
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


def test_offset_voting_cannot_chain_separated_matches(tmp_path: Path):
    database = tmp_path / "bounded-window.sqlite3"
    initialize(database)
    query = [Fingerprint(100 + index, float(index), 0, 0, 0) for index in range(6)]
    with connect(database) as db:
        for track_id in ("chain", "aligned"):
            db.execute(
                "INSERT INTO tracks(id,title,artist,audio_path,audio_sha256,duration_seconds) "
                "VALUES(?,?,?,?,?,?)",
                (track_id, track_id, "test", "missing-audio", track_id, 20),
            )
        scattered = [(fp.key, "chain", fp.time_seconds + index * 0.24)
                     for index, fp in enumerate(query)]
        aligned = [(fp.key, "aligned", fp.time_seconds + offset)
                   for fp, offset in zip(query, (8.0, 8.023))]
        db.executemany(
            "INSERT INTO fingerprints(fingerprint_hash,track_id,anchor_time) VALUES(?,?,?)",
            scattered + aligned + [aligned[0]] * 3,
        )

    result = match_fingerprints(query, database, min_votes=0, min_coverage=0, min_margin=0)

    aligned_candidate, scattered_candidate = result["candidates"]
    assert aligned_candidate["track"]["id"] == "aligned"
    assert aligned_candidate["votes"] == 5
    assert aligned_candidate["distinct_query_fingerprints"] == 2
    assert aligned_candidate["offset_histogram"][0]["span_seconds"] == pytest.approx(0.023)
    assert scattered_candidate["distinct_query_fingerprints"] == 1
    assert len(scattered_candidate["offset_histogram"]) == 6
