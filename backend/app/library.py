from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .audio import SAMPLE_RATE, decode_audio
from .fingerprint import Fingerprint, make_fingerprints

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "soundmatch.sqlite3"
OFFSET_WINDOW_SECONDS = 0.04
FINGERPRINT_VERSION = 2
MATCHER_VERSION = "offset-40ms-strong-peaks-v2"
# Measured on the 33-track index with 12-second held-out queries.
MIN_INDEX_FINGERPRINTS = 32
MIN_MATCH_VOTES = 16
MIN_COVERAGE = 0.01
MIN_MARGIN = 0.10


def active_thresholds() -> dict[str, float]:
    path = DATA_DIR / "evaluation" / "thresholds.json"
    if path.exists():
        try:
            value = json.loads(path.read_text())
            if isinstance(value, dict) and value.get("matcher_version") == MATCHER_VERSION:
                return {"min_votes": int(value["min_votes"]), "min_coverage": float(value["min_coverage"]),
                        "min_margin": float(value["min_margin"])}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return {"min_votes": MIN_MATCH_VOTES, "min_coverage": MIN_COVERAGE, "min_margin": MIN_MARGIN}


def connect(path: str | Path = DB_PATH) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path: str | Path = DB_PATH) -> None:
    with connect(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS tracks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            artist TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            collection TEXT NOT NULL DEFAULT 'local',
            source_id TEXT,
            source_url TEXT NOT NULL DEFAULT '',
            source_page TEXT NOT NULL DEFAULT '',
            license_name TEXT NOT NULL DEFAULT '',
            license_url TEXT NOT NULL DEFAULT '',
            attribution TEXT NOT NULL DEFAULT '',
            audio_path TEXT NOT NULL,
            audio_sha256 TEXT NOT NULL UNIQUE,
            duration_seconds REAL NOT NULL,
            fingerprint_count INTEGER NOT NULL DEFAULT 0,
            indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS tracks_source_id ON tracks(source_id) WHERE source_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS fingerprints (
            fingerprint_hash INTEGER NOT NULL,
            track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
            anchor_time REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS fingerprints_by_hash ON fingerprints(fingerprint_hash);
        CREATE INDEX IF NOT EXISTS fingerprints_by_track ON fingerprints(track_id);
        """)
        columns = {row[1] for row in db.execute("PRAGMA table_info(tracks)")}
        if "collection" not in columns:
            db.execute("ALTER TABLE tracks ADD COLUMN collection TEXT NOT NULL DEFAULT 'local'")
        db.execute("CREATE INDEX IF NOT EXISTS tracks_by_collection ON tracks(collection)")

        if db.execute("PRAGMA user_version").fetchone()[0] == 0 and not db.execute(
            "SELECT 1 FROM tracks LIMIT 1"
        ).fetchone():
            db.execute(f"PRAGMA user_version={FINGERPRINT_VERSION}")


def _require_current_index(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] != FINGERPRINT_VERSION:
        raise ValueError("Rebuild the fingerprint index with backend/scripts/rebuild_fingerprints.py")


def _insert_fingerprints(db: sqlite3.Connection, track_id: str, fingerprints: list[Fingerprint]) -> None:
    db.executemany(
        "INSERT INTO fingerprints(fingerprint_hash, track_id, anchor_time) VALUES (?, ?, ?)",
        ((f.key, track_id, f.time_seconds) for f in fingerprints),
    )


def import_audio(
    source: str | Path | bytes,
    *,
    title: str,
    artist: str,
    category: str = "",
    collection: str = "local",
    source_id: str | None = None,
    source_url: str = "",
    source_page: str = "",
    license_name: str = "User supplied",
    license_url: str = "",
    attribution: str = "",
    source_name: str = "",
    db_path: str | Path = DB_PATH,
    audio_dir: str | Path = AUDIO_DIR,
) -> dict[str, Any]:
    initialize(db_path)
    samples = decode_audio(source)
    duration = samples.size / SAMPLE_RATE
    if not 2.0 <= duration <= 900.0:
        raise ValueError("Audio must be between 2 seconds and 15 minutes")
    fingerprints, _ = make_fingerprints(samples)
    if len(fingerprints) < MIN_INDEX_FINGERPRINTS:
        raise ValueError("Audio did not contain enough distinct sound peaks to index")
    if isinstance(source, bytes):
        raw = source
    else:
        raw = Path(source).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()

    with connect(db_path) as db:
        _require_current_index(db)
        duplicate = db.execute("SELECT * FROM tracks WHERE audio_sha256=?", (digest,)).fetchone()
        if duplicate:
            return {**dict(duplicate), "duplicate": True}
        if source_id and db.execute("SELECT 1 FROM tracks WHERE source_id=?", (source_id,)).fetchone():
            raise ValueError(f"Source track {source_id!r} is already indexed")
        directory = Path(audio_dir)
        directory.mkdir(parents=True, exist_ok=True)
        track_id = source_id or f"local-{uuid.uuid4().hex[:12]}"
        suffix = Path(source).suffix.lower() if not isinstance(source, bytes) else Path(source_name).suffix.lower()
        destination = directory / f"{track_id}{suffix or '.audio'}"
        destination.write_bytes(raw)
        try:
            db.execute(
                """INSERT INTO tracks(id,title,artist,category,collection,source_id,source_url,source_page,
                   license_name,license_url,attribution,audio_path,audio_sha256,duration_seconds,fingerprint_count)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (track_id, title.strip(), artist.strip(), category, collection, source_id, source_url, source_page,
                 license_name, license_url, attribution, str(destination), digest, duration, len(fingerprints)),
            )
            _insert_fingerprints(db, track_id, fingerprints)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
    return {"id": track_id, "title": title, "artist": artist, "collection": collection, "duration_seconds": duration,
            "fingerprint_count": len(fingerprints), "audio_sha256": digest, "duplicate": False}


def delete_track(track_id: str, db_path: str | Path = DB_PATH) -> bool:
    with connect(db_path) as db:
        row = db.execute("SELECT audio_path FROM tracks WHERE id=?", (track_id,)).fetchone()
        if not row:
            return False
        db.execute("DELETE FROM tracks WHERE id=?", (track_id,))
    Path(row["audio_path"]).unlink(missing_ok=True)
    return True


def list_tracks(query: str = "", db_path: str | Path = DB_PATH, collection: str | None = None) -> list[dict[str, Any]]:
    with connect(db_path) as db:
        if query.strip() and collection:
            needle = f"%{query.strip()}%"
            rows = db.execute(
                "SELECT * FROM tracks WHERE (title LIKE ? OR artist LIKE ?) AND collection=? ORDER BY title",
                (needle, needle, collection),
            )
        elif query.strip():
            needle = f"%{query.strip()}%"
            rows = db.execute("SELECT * FROM tracks WHERE title LIKE ? OR artist LIKE ? ORDER BY title", (needle, needle))
        elif collection:
            rows = db.execute("SELECT * FROM tracks WHERE collection=? ORDER BY title", (collection,))
        else:
            rows = db.execute("SELECT * FROM tracks ORDER BY title")
        return [dict(row) for row in rows]


def get_track(track_id: str, db_path: str | Path = DB_PATH) -> dict[str, Any] | None:
    with connect(db_path) as db:
        row = db.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
        return dict(row) if row else None


def library_stats(db_path: str | Path = DB_PATH) -> dict[str, Any]:
    with connect(db_path) as db:
        n_tracks = db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        n_fingerprints = db.execute("SELECT COUNT(*) FROM fingerprints").fetchone()[0]
        collection_stats = {
            row[0]: {"track_count": row[1], "fingerprint_count": row[2]}
            for row in db.execute(
                "SELECT collection,COUNT(*),SUM(fingerprint_count) FROM tracks GROUP BY collection ORDER BY collection"
            )
        }
        # Files may live alongside a temporary test database, so sum their actual sizes.
        paths = [r[0] for r in db.execute("SELECT audio_path FROM tracks")]
    audio_bytes = sum(Path(p).stat().st_size for p in paths if Path(p).exists())
    index_bytes = Path(db_path).stat().st_size if Path(db_path).exists() else 0
    return {"track_count": n_tracks, "fingerprint_count": n_fingerprints,
            "audio_bytes": audio_bytes, "index_bytes": index_bytes, "collections": collection_stats}


def offset_clusters(pairs: list[tuple[float, int]]) -> list[dict]:
    """Rank bounded offset windows by the number of distinct query instances."""
    pairs.sort()
    counts: Counter[int] = Counter()
    windows = []
    end = 0
    for start, (offset, query_index) in enumerate(pairs):
        while end < len(pairs) and pairs[end][0] - offset <= OFFSET_WINDOW_SECONDS + 1e-9:
            counts[pairs[end][1]] += 1
            end += 1
        # Only inspect the first vote at each left edge.
        if start == 0 or offset - pairs[start - 1][0] > 1e-9:
            median = (pairs[(start + end - 1) // 2][0] + pairs[(start + end) // 2][0]) / 2
            windows.append((len(counts), end - start, median, pairs[end - 1][0] - offset))
        counts[query_index] -= 1
        if not counts[query_index]:
            del counts[query_index]

    clusters = {}
    for support, votes, center, span in sorted(windows, key=lambda row: (-row[0], -row[1], row[2])):
        # Overlapping windows around one peak should not look like competing timestamps.
        bucket = math.floor(center / OFFSET_WINDOW_SECONDS)
        if any(other in clusters and abs(center - clusters[other]["offset_seconds"]) <= OFFSET_WINDOW_SECONDS
               for other in range(bucket - 1, bucket + 2)):
            continue
        clusters[bucket] = {"offset_seconds": center, "votes": votes,
                            "distinct_query_fingerprints": support,
                            "span_seconds": round(span, 3)}
        if len(clusters) == 100:
            break
    return [{**cluster, "offset_seconds": round(cluster["offset_seconds"], 3)}
            for cluster in clusters.values()]


def match_fingerprints(
    query: list[Fingerprint], db_path: str | Path = DB_PATH, *,
    min_votes: int | None = None, min_coverage: float | None = None, min_margin: float | None = None,
) -> dict[str, Any]:
    thresholds = active_thresholds()
    min_votes = thresholds["min_votes"] if min_votes is None else min_votes
    min_coverage = thresholds["min_coverage"] if min_coverage is None else min_coverage
    min_margin = thresholds["min_margin"] if min_margin is None else min_margin
    if not query:
        return {"matched": False, "reason": "No stable musical peaks were found", "candidates": []}
    offsets: dict[str, list[tuple[float, int]]] = defaultdict(list)
    query_by_hash: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for query_index, fp in enumerate(query):
        query_by_hash[fp.key].append((query_index, fp.time_seconds))
    hashes = list(query_by_hash)
    with connect(db_path) as db:
        _require_current_index(db)
        for start in range(0, len(hashes), 700):
            block = hashes[start : start + 700]
            marks = ",".join("?" for _ in block)
            rows = db.execute(
                f"SELECT fingerprint_hash,track_id,anchor_time FROM fingerprints WHERE fingerprint_hash IN ({marks})", block
            )
            for key, track_id, reference_time in rows:
                offsets[track_id].extend(
                    (reference_time - query_time, query_index)
                    for query_index, query_time in query_by_hash[key]
                )
        tracks = {r["id"]: dict(r) for r in db.execute("SELECT * FROM tracks")}
    candidates = []
    for track_id, pairs in offsets.items():
        clusters = offset_clusters(pairs)
        winning_cluster = clusters[0]
        alternatives = [item for item in clusters[:5]
                        if item["distinct_query_fingerprints"] >=
                        winning_cluster["distinct_query_fingerprints"] * 0.28]
        vote_coverage = min(1.0, winning_cluster["votes"] / len(query))
        coverage = winning_cluster["distinct_query_fingerprints"] / len(query)
        candidates.append({
            "track": tracks[track_id], "votes": winning_cluster["votes"], "coverage": coverage,
            "vote_coverage": vote_coverage,
            "distinct_query_fingerprints": winning_cluster["distinct_query_fingerprints"],
            "offset_seconds": winning_cluster["offset_seconds"], "offset_alternatives": alternatives,
            "timestamp_ambiguous": len(alternatives) > 1 and
            alternatives[1]["distinct_query_fingerprints"] >=
            winning_cluster["distinct_query_fingerprints"] * 0.45,
            "offset_histogram": clusters,
        })
    candidates.sort(key=lambda item: (item["distinct_query_fingerprints"], item["votes"]), reverse=True)
    if not candidates:
        return {"matched": False, "reason": "No fingerprint hashes were found in this library", "candidates": []}
    top = candidates[0]
    runner_up = candidates[1]["votes"] if len(candidates) > 1 else 0
    runner_up_distinct = candidates[1]["distinct_query_fingerprints"] if len(candidates) > 1 else 0
    margin = (top["distinct_query_fingerprints"] - runner_up_distinct) / max(
        top["distinct_query_fingerprints"], 1)
    vote_margin = (top["votes"] - runner_up) / max(top["votes"], 1)
    accepted = top["votes"] >= min_votes and top["coverage"] >= min_coverage and margin >= min_margin
    return {"matched": accepted, "reason": "" if accepted else "The strongest match was not distinct enough",
            "match": top if accepted else None, "candidates": candidates[:5], "query_fingerprints": len(query),
            "runner_up_votes": runner_up, "runner_up_distinct_query_fingerprints": runner_up_distinct,
            "margin": margin, "vote_margin": vote_margin}


def recognize_samples(
    samples, db_path: str | Path = DB_PATH, *,
    min_votes: int | None = None, min_coverage: float | None = None, min_margin: float | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    fingerprints, _ = make_fingerprints(samples)
    result = match_fingerprints(fingerprints, db_path, min_votes=min_votes,
                                min_coverage=min_coverage, min_margin=min_margin)
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    result["fingerprint_count"] = len(fingerprints)
    return result


def recognize_audio(source: str | Path | bytes, db_path: str | Path = DB_PATH) -> tuple[Any, dict[str, Any]]:
    started = time.perf_counter()
    samples = decode_audio(source)
    result = recognize_samples(samples, db_path)
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return samples, result
