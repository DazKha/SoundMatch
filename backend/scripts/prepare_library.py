from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.library import DB_PATH, import_audio, initialize

MANIFEST = Path(__file__).resolve().parents[1] / "data" / "manifest.json"
HOLDOUT_MANIFEST = Path(__file__).resolve().parents[1] / "data" / "evaluation_manifest.json"


def prepare(manifest_path: Path = MANIFEST, limit: int | None = None, db_path: Path = DB_PATH) -> list[dict]:
    manifest = json.loads(manifest_path.read_text())
    tracks = manifest["tracks"][:limit]
    initialize(db_path)
    output = []
    with tempfile.TemporaryDirectory(prefix="soundmatch-download-") as directory:
        for item in tracks:
            suffix = Path(item["file_name"]).suffix
            cached = Path(directory) / f"{item['source_id']}{suffix}"
            if not cached.exists():
                request = urllib.request.Request(item["source_url"], headers={"User-Agent": "SoundMatch-CS232/1.0"})
                with urllib.request.urlopen(request, timeout=45) as response, cached.open("wb") as target:
                    while block := response.read(256 * 1024):
                        target.write(block)
            digest = hashlib.sha256(cached.read_bytes()).hexdigest()
            if digest != item["sha256"]:
                raise ValueError(f"SHA-256 mismatch for {item['source_id']}: {digest}")
            result = import_audio(
                cached, title=item["title"], artist=item["artist"], category=item["category"],
                collection="generated",
                source_id=item["source_id"], source_url=item["source_url"], source_page=item["source_page"],
                license_name=item["license_name"], license_url=item["license_url"], attribution=item["attribution"],
                db_path=db_path,
            )
            output.append(result)
            print(f"{item['source_id']}: {result['fingerprint_count']:,} fingerprints" + (" (already indexed)" if result.get("duplicate") else ""))
    holdout = json.loads(HOLDOUT_MANIFEST.read_text())
    evaluation_audio = Path(__file__).resolve().parents[1] / "data" / "evaluation" / f"{holdout['source_id']}.mp3"
    evaluation_audio.parent.mkdir(parents=True, exist_ok=True)
    if not evaluation_audio.exists() or hashlib.sha256(evaluation_audio.read_bytes()).hexdigest() != holdout["sha256"]:
        request = urllib.request.Request(holdout["source_url"], headers={"User-Agent": "SoundMatch-CS232/1.0"})
        with urllib.request.urlopen(request, timeout=45) as response, evaluation_audio.open("wb") as target:
            while block := response.read(256 * 1024):
                target.write(block)
    if hashlib.sha256(evaluation_audio.read_bytes()).hexdigest() != holdout["sha256"]:
        raise ValueError(f"SHA-256 mismatch for held-out song {holdout['source_id']}")
    print(f"Held out for unknown-song evaluation: {holdout['source_id']} (not indexed)")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download and fingerprint the curated CC0 sample library")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--limit", type=int, default=None, help="Import only the first N manifest entries")
    parser.add_argument("--database", type=Path, default=DB_PATH)
    args = parser.parse_args()
    prepare(args.manifest, args.limit, args.database)
