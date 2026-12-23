from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.library import DB_PATH, import_audio, list_tracks


def test_api_sample_upload_duplicate_preview_and_delete(tmp_path: Path):
    tracks = list_tracks(db_path=DB_PATH, collection="local")
    if not tracks:
        pytest.skip("Prepare the local playlist before the audio-backed API integration test")
    source = Path(tracks[0]["audio_path"])
    database = tmp_path / "test.sqlite3"
    audio_dir = tmp_path / "audio"
    imported = import_audio(source, title="Test Track", artist="Test Artist", source_id="test-track",
                            db_path=database, audio_dir=audio_dir)
    app = create_app(database)
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"ok": True}
        sample = client.post("/api/sample").json()
        assert sample["candidates"]
        assert sample["candidates"][0]["track"]["id"] == "test-track"
        if sample["matched"]:
            assert sample["match"]["track"]["id"] == "test-track"
            assert sample["match"]["track"]["collection"] == "local"
        browser_capture = tmp_path / "browser-capture.webm"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(source), "-t", "5",
                        "-c:a", "libopus", "-b:a", "96k", "-f", "webm", "-y",
                        str(browser_capture)], check=True, capture_output=True)
        uploaded = client.post("/api/recognize", files={
            "file": (browser_capture.name, browser_capture.read_bytes(), "audio/webm")
        })
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["fingerprint_count"] > 0
        local_library = client.get("/api/library", params={"collection": "local"}).json()
        assert [track["id"] for track in local_library["tracks"]] == ["test-track"]
        assert local_library["stats"]["collections"]["local"]["track_count"] == 1
        inspection = client.get("/api/inspect/test-track", params={"start_seconds": 6})
        assert inspection.status_code == 200
        assert inspection.json()["spectrogram"]
        preview = client.get("/api/tracks/test-track/audio")
        assert preview.status_code == 200 and preview.content
        data = source.read_bytes()
        duplicate = client.post("/api/import", data={"title": "Duplicate", "artist": "Test"},
                                files={"file": ("duplicate.mp3", data, "audio/mpeg")})
        assert duplicate.status_code == 200
        assert duplicate.json()["track"]["duplicate"]
        deletion = client.delete("/api/tracks/test-track")
        assert deletion.status_code == 200
        assert client.get("/api/library").json()["stats"]["track_count"] == 0
    assert not (audio_dir / "test-track.mp3").exists()
