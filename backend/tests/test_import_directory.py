from __future__ import annotations

import json
from pathlib import Path

import scripts.import_directory as importer
from scripts.import_directory import metadata


def test_playlist_filename_fallback_removes_rank_and_official_video_suffix():
    parsed = metadata(Path("01 - Ed Sheeran - Shape of You (Official Music Video).mp3"))
    assert parsed["artist"] == "Ed Sheeran"
    assert parsed["title"] == "Shape of You"


def test_playlist_filename_fallback_supports_full_width_separator_and_punctuation():
    parsed = metadata(Path("09 - Passenger ｜ Let Her Go (Official Video).mp3"))
    assert parsed["artist"] == "Passenger"
    assert parsed["title"] == "Let Her Go"
    parsed = metadata(Path("12 - Justin Bieber - What Do You Mean？.mp3"))
    assert parsed["title"] == "What Do You Mean?"


def test_playlist_filename_fallback_keeps_featured_artist_and_removes_source_suffix():
    parsed = metadata(Path("13 - Wiz Khalifa - See You Again ft. Charlie Puth [Official Video] Furious 7 Soundtrack.mp3"))
    assert parsed["artist"] == "Wiz Khalifa"
    assert parsed["title"] == "See You Again ft. Charlie Puth"


def test_import_errors_are_written_to_a_report(tmp_path: Path, monkeypatch):
    audio = tmp_path / "Beyoncé - Halo.mp3"
    audio.write_bytes(b"not decodable")
    monkeypatch.setattr(importer, "REPORT_DIR", tmp_path / "reports")
    monkeypatch.setattr(importer, "import_audio", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad audio")))

    report = importer.import_directory(tmp_path, tmp_path / "test.sqlite3")

    assert report["errors"][0]["error"] == "bad audio"
    stored = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
    assert stored["supported_files_scanned"] == 1
    assert stored["collection"] == "local"
