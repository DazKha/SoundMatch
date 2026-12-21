from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.library import DATA_DIR, DB_PATH, connect, get_track, import_audio

CHART_MANIFEST = DATA_DIR / "real_world" / "chart_manifest.json"
SUPPORTED = {".mp3", ".m4a", ".aac", ".wav", ".flac"}
REPORT_DIR = DATA_DIR / "import_reports"


def normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(character for character in decomposed if character.isalnum())


def read_tags(path: Path) -> dict[str, str]:
    command = ["ffprobe", "-v", "error", "-show_entries", "format_tags=title,artist,album,date,year",
               "-of", "json", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
        tags = json.loads(result.stdout).get("format", {}).get("tags", {}) if result.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        tags = {}
    normalized = {key.casefold(): str(value).strip() for key, value in tags.items()}
    return {key: normalized.get(key, "") for key in ("title", "artist", "album", "date", "year")}


def metadata(path: Path) -> dict[str, str]:
    tags = read_tags(path)
    stem = path.stem.strip()
    if not tags["title"]:
        parts = re.split(r"\s+[–—-]\s+", stem, maxsplit=1)
        if len(parts) == 2:
            tags["artist"], tags["title"] = parts[0].strip(), parts[1].strip()
        else:
            tags["title"] = stem
    if not tags["artist"]:
        tags["artist"] = "Unknown artist"
    tags["title"] = re.sub(r"\s*\((?:19|20)\d{2}\)\s*$", "", tags["title"]).strip()
    return tags


def chart_match(tags: dict[str, str], songs: list[dict[str, Any]]) -> dict[str, Any] | None:
    title = normalize(tags["title"])
    artist = normalize(tags["artist"])
    candidates = [song for song in songs if normalize(song["title"]) == title]
    exact = [song for song in candidates if normalize(song["artist"]) == artist]
    if len(exact) == 1:
        return exact[0]
    if len(candidates) == 1 and (not artist or artist == normalize("Unknown artist")):
        return candidates[0]
    if len(candidates) == 1:
        chart_artist = normalize(candidates[0]["artist"])
        if len(chart_artist) >= 5 and (chart_artist in artist or artist in chart_artist):
            return candidates[0]
    return None


def import_directory(directory: Path, collection: str = "local", db_path: Path = DB_PATH) -> dict[str, Any]:
    directory = directory.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Not a directory: {directory}")
    files = sorted(path for path in directory.rglob("*") if path.is_file() and path.suffix.casefold() in SUPPORTED)
    chart_songs = json.loads(CHART_MANIFEST.read_text(encoding="utf-8"))["songs"] if collection == "popular" else []
    matched_ids: set[str] = set()
    imported: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    unmatched: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []

    for path in files:
        tags = metadata(path)
        song = chart_match(tags, chart_songs) if collection == "popular" else None
        if collection == "popular" and song is None:
            unmatched.append({"path": str(path), "title": tags["title"], "artist": tags["artist"]})
            continue
        if song:
            title, artist, track_collection = song["title"], song["artist"], "popular-us-uk"
            source_id = song["chart_id"]
        else:
            title, artist, track_collection = tags["title"], tags["artist"], "local"
            source_id = None
        try:
            result = import_audio(
                path, title=title, artist=artist, category=tags.get("album", ""), collection=track_collection,
                source_id=source_id, source_page=song["chart_source_url"] if song else "",
                license_name="User supplied (not verified)",
                license_url="", attribution="", source_name=path.name, db_path=db_path,
                audio_dir=Path(db_path).parent / "audio" / "imports",
            )
            was_duplicate = bool(result["duplicate"])
            if result["duplicate"] and song:
                with connect(db_path) as db:
                    current = db.execute("SELECT source_id FROM tracks WHERE id=?", (result["id"],)).fetchone()
                    if current and (current["source_id"] in (None, song["chart_id"])):
                        db.execute("UPDATE tracks SET collection=?, source_id=?, title=?, artist=? WHERE id=?",
                                   ("popular-us-uk", song["chart_id"], song["title"], song["artist"], result["id"]))
                    else:
                        raise ValueError("Audio hash already belongs to another chart entry")
                result = {**(get_track(result["id"], db_path) or result), "duplicate": True}
            record = {"path": str(path), "id": result["id"], "title": result["title"],
                      "artist": result["artist"], "fingerprint_count": result["fingerprint_count"]}
            (duplicates if was_duplicate else imported).append(record)
            if song:
                matched_ids.add(song["chart_id"])
        except Exception as error:
            errors.append({"path": str(path), "error": str(error)})

    missing = ([{"chart_id": song["chart_id"], "title": song["title"], "artist": song["artist"],
                 "chart_rank": song["chart_rank"], "chart_country": song["chart_country"]}
                for song in chart_songs if song["chart_id"] not in matched_ids]
               if collection == "popular" else [])
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "directory": str(directory),
              "collection": collection, "supported_files_scanned": len(files), "imported": imported,
              "duplicates": duplicates, "unmatched_files": unmatched, "missing_chart_tracks": missing,
              "errors": errors}
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{collection}.json"
    report["report_path"] = str(report_path)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Index local music without changing its source format.")
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--collection", choices=("local", "popular"), default="local")
    parser.add_argument("--database", type=Path, default=DB_PATH)
    args = parser.parse_args()
    print(json.dumps(import_directory(args.directory, args.collection, args.database), indent=2, ensure_ascii=False))
