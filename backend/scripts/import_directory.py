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
from app.library import DB_PATH, DATA_DIR, import_audio

SUPPORTED = {".mp3", ".m4a", ".aac", ".wav", ".flac"}
REPORT_DIR = DATA_DIR / "import_reports"


def read_tags(path: Path) -> dict[str, str]:
    command = ["ffprobe", "-v", "error", "-show_entries", "format_tags=title,artist,album,date,year",
               "-of", "json", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
        tags = json.loads(result.stdout).get("format", {}).get("tags", {}) if result.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        tags = {}
    normalized = {str(key).casefold(): unicodedata.normalize("NFKC", str(value)).strip()
                  for key, value in tags.items()}
    return {key: normalized.get(key, "") for key in ("title", "artist", "album", "date", "year")}


def _clean_title(title: str) -> str:
    title = unicodedata.normalize("NFKC", title)
    title = re.sub(r"\s*[\[(]\s*official\s+.*?[\])]\s*(?=(?:ft\.?|feat\.?)\s|$)", " ", title,
                   flags=re.IGNORECASE)
    title = re.sub(r"\s*[\[(]\s*official\s+[^)\]]*[\])]", " ", title, flags=re.IGNORECASE)
    title = re.sub(r"\s*\(\s*lyric\s*\)", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s*\(\s*purpose\s*[:：].*?\)", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s+Furious\s+7\s+Soundtrack\s*$", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s*\((?:19|20)\d{2}\)\s*$", "", title)
    return re.sub(r"\s+", " ", title).strip(" -–—|｜")


def metadata(path: Path) -> dict[str, str]:
    tags = read_tags(path)
    stem = unicodedata.normalize("NFKC", path.stem.strip())
    if not tags["title"]:
        stem = re.sub(r"^\s*\d{1,3}\s*[-–—]\s*", "", stem)
        parts = re.split(r"\s+[-–—|｜]\s+", stem, maxsplit=1)
        if len(parts) == 2:
            tags["artist"], tags["title"] = parts[0].strip(), parts[1].strip()
        else:
            tags["title"] = stem
    if not tags["artist"]:
        tags["artist"] = "Unknown artist"
    tags["title"] = _clean_title(tags["title"])
    return tags


def import_directory(directory: Path, db_path: Path = DB_PATH) -> dict[str, Any]:
    directory = directory.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Not a directory: {directory}")
    files = sorted(path for path in directory.rglob("*")
                   if path.is_file() and path.suffix.casefold() in SUPPORTED)
    imported: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for path in files:
        tags = metadata(path)
        try:
            result = import_audio(
                path, title=tags["title"], artist=tags["artist"], category=tags.get("album", ""),
                collection="local", license_name="User supplied (not verified)",
                source_name=path.name, db_path=db_path,
                audio_dir=Path(db_path).parent / "audio" / "imports",
            )
            record = {"path": str(path), "id": result["id"], "title": result["title"],
                      "artist": result["artist"], "audio_sha256": result["audio_sha256"],
                      "fingerprint_count": result["fingerprint_count"]}
            (duplicates if result["duplicate"] else imported).append(record)
        except Exception as error:
            errors.append({"path": str(path), "error": str(error)})

    report = {"created_at": datetime.now(timezone.utc).isoformat(), "directory": str(directory),
              "collection": "local", "supported_files_scanned": len(files), "imported": imported,
              "duplicates": duplicates, "unmatched_files": [], "errors": errors}
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-playlist.json"
    report["report_path"] = str(report_path)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Index audio in one local playlist folder.")
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--database", type=Path, default=DB_PATH)
    args = parser.parse_args()
    print(json.dumps(import_directory(args.directory, args.database), indent=2, ensure_ascii=False))
