from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.library import DATA_DIR, DB_PATH, import_audio

MANIFEST = DATA_DIR / "real_world" / "licensed_artist_manifest.json"
AUDIO_DIR = DATA_DIR / "audio" / "real-world-licensed"
REPORT = DATA_DIR / "real_world" / "prepare_report.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(item: dict[str, Any]) -> Path:
    path = AUDIO_DIR / f"{item['source_id']}.mp3"
    expected = item["audio_sha256"]
    if path.exists() and sha256(path) == expected:
        return path
    request = urllib.request.Request(item["audio_url"], headers={"User-Agent": "SoundMatch/1.1 student project"})
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = response.read(30 * 1024 * 1024 + 1)
            if len(payload) > 30 * 1024 * 1024:
                raise ValueError("Download exceeded the 30 MiB per-track limit")
            actual = hashlib.sha256(payload).hexdigest()
            if actual != expected:
                raise ValueError(f"SHA-256 mismatch for {item['title']}: {actual}")
            AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".mp3.tmp")
            temporary.write_bytes(payload)
            temporary.replace(path)
            return path
        except (OSError, urllib.error.URLError, ValueError) as error:
            last_error = error
            if attempt == 2:
                break
    raise RuntimeError(f"Could not prepare {item['title']}: {last_error}")


def prepare(manifest_path: Path = MANIFEST, db_path: Path = DB_PATH, workers: int = 2) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    indexed = [item for item in manifest["tracks"] if item["role"] == "indexed"]
    unknown = [item for item in manifest["tracks"] if item["role"] == "unknown_holdout"]
    prepared: dict[str, Path] = {}
    errors: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 3))) as pool:
        futures = {pool.submit(download, item): item for item in manifest["tracks"]}
        for future in as_completed(futures):
            item = futures[future]
            try:
                prepared[item["source_id"]] = future.result()
            except Exception as error:
                errors.append({"title": item["title"], "error": str(error)})

    imported: list[dict[str, Any]] = []
    for item in indexed:
        path = prepared.get(item["source_id"])
        if path is None:
            continue
        result = import_audio(
            path, title=item["title"], artist=item["artist"], category=item.get("genre", ""),
            collection="real-world-licensed", source_id=item["source_id"], source_url=item["audio_url"],
            source_page=item["source_page"], license_name=item["license_name"],
            license_url=item["license_url"], attribution=item["attribution"], db_path=db_path,
            audio_dir=AUDIO_DIR,
        )
        imported.append({"title": item["title"], "id": result["id"], "duplicate": result["duplicate"],
                         "fingerprint_count": result["fingerprint_count"]})

    result = {"indexed_target": len(indexed), "indexed_prepared": len(imported),
              "unknown_holdout_target": len(unknown),
              "unknown_holdout_prepared": sum(item["source_id"] in prepared for item in unknown),
              "indexed": imported, "errors": errors}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download, verify, and index the pinned licensed real-artist set.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    print(json.dumps(prepare(args.manifest, args.database, args.workers), indent=2))
