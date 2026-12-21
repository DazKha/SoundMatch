from __future__ import annotations

import json
from pathlib import Path

import scripts.import_directory as importer
from scripts.import_directory import chart_match, metadata, normalize

MANIFEST = Path(__file__).resolve().parents[1] / "data" / "real_world" / "chart_manifest.json"


def test_filename_fallback_extracts_artist_and_title():
    parsed = metadata(Path("Beyoncé - Halo (2008).mp3"))
    assert parsed["artist"] == "Beyoncé"
    assert parsed["title"] == "Halo"
    assert normalize(parsed["artist"]) == "beyonce"


def test_chart_import_matches_normalized_title_and_artist():
    songs = json.loads(MANIFEST.read_text(encoding="utf-8"))["songs"]
    match = chart_match({"title": "All I Want for Christmas Is You", "artist": "Mariah Carey"}, songs)
    assert match is not None
    assert match["chart_id"] == "us-hot100-20261219-01"


def test_chart_import_leaves_unmatched_local_track_out_of_popular_collection():
    songs = json.loads(MANIFEST.read_text(encoding="utf-8"))["songs"]
    assert chart_match({"title": "Definitely Not a Chart Song", "artist": "Unknown artist"}, songs) is None


def test_failed_chart_audio_import_remains_reported_as_missing(tmp_path: Path, monkeypatch):
    audio = tmp_path / "All I Want for Christmas Is You - Mariah Carey.mp3"
    audio.write_bytes(b"not decodable")
    monkeypatch.setattr(importer, "REPORT_DIR", tmp_path / "reports")
    monkeypatch.setattr(importer, "metadata", lambda _path: {
        "title": "All I Want for Christmas Is You", "artist": "Mariah Carey", "album": "", "date": "", "year": ""
    })
    monkeypatch.setattr(importer, "import_audio", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad audio")))

    report = importer.import_directory(tmp_path, "popular", tmp_path / "test.sqlite3")

    assert report["errors"][0]["error"] == "bad audio"
    assert report["missing_chart_tracks"][0]["chart_id"] == "us-hot100-20261219-01"
