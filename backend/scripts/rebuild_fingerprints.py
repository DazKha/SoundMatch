"""Rebuild fingerprint rows in a separate database using the indexed playlist files."""
from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.audio import decode_audio
from app.fingerprint import make_fingerprints
from app.library import DB_PATH, FINGERPRINT_VERSION, _insert_fingerprints, connect, list_tracks


def rebuild(source: Path, output: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".reindex-", dir=output.parent) as directory:
        candidate = Path(directory) / "index.sqlite3"
        with sqlite3.connect(source) as original, sqlite3.connect(candidate) as copy:
            original.backup(copy)
        tracks = list_tracks(db_path=candidate)
        if not tracks:
            raise ValueError("Index the playlist before rebuilding its fingerprints")
        with connect(candidate) as db:
            db.execute("DROP INDEX fingerprints_by_hash")
            db.execute("DROP INDEX fingerprints_by_track")
            db.execute("DELETE FROM fingerprints")
            for track in tracks:
                fingerprints, _ = make_fingerprints(decode_audio(track["audio_path"]))
                if not fingerprints:
                    raise ValueError(f"No fingerprints for {track['title']}")
                _insert_fingerprints(db, track["id"], fingerprints)
                db.execute("UPDATE tracks SET fingerprint_count=? WHERE id=?", (len(fingerprints), track["id"]))
                print(f"{track['title']} · {len(fingerprints):,} fingerprints", flush=True)
            db.execute("CREATE INDEX fingerprints_by_hash ON fingerprints(fingerprint_hash)")
            db.execute("CREATE INDEX fingerprints_by_track ON fingerprints(track_id)")
            db.execute(f"PRAGMA user_version={FINGERPRINT_VERSION}")
        with connect(candidate) as db:
            db.execute("VACUUM")
        # Link only after the rebuild succeeds. An existing destination is preserved.
        output.hardlink_to(candidate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rebuild(args.database, args.output)
