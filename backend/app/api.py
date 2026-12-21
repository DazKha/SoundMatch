from __future__ import annotations

from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .audio import SAMPLE_RATE, decode_audio
from .evaluation import V11_DATASETS, V11_RESULT_DIR, run_dataset_evaluation
from .inspection import inspect_samples
from .library import (DB_PATH, delete_track, get_track, import_audio, initialize,
                      library_stats, list_tracks, recognize_samples)

MAX_UPLOAD_BYTES = 30 * 1024 * 1024
PUBLIC_TRACK_FIELDS = ("id", "title", "artist", "category", "collection", "source_id", "source_url", "source_page",
                       "license_name", "license_url", "attribution", "duration_seconds", "fingerprint_count")


def public_track(track: dict) -> dict:
    return {key: track.get(key) for key in PUBLIC_TRACK_FIELDS}


def public_recognition(result: dict) -> dict:
    if result.get("match"):
        result["match"]["track"] = public_track(result["match"]["track"])
    for candidate in result.get("candidates", []):
        candidate["track"] = public_track(candidate["track"])
    return result


def create_app(db_path: str | Path = DB_PATH) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize(app.state.db_path)
        yield

    app = FastAPI(title="SoundMatch", version="1.1", description="Local music fingerprinting for CS232",
                  lifespan=lifespan)
    app.state.db_path = db_path
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"],
        allow_methods=["*"], allow_headers=["*"],
    )

    async def read_upload(file: UploadFile) -> bytes:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Audio files must be 30 MB or smaller")
        if not data:
            raise HTTPException(400, "Choose an audio file first")
        return data

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/library")
    def library(search: str = "", collection: str | None = None):
        tracks = list_tracks(search, app.state.db_path, collection=collection)
        return {"tracks": [public_track(track) for track in tracks], "stats": library_stats(app.state.db_path)}

    @app.get("/api/library/stats")
    def stats():
        return library_stats(app.state.db_path)

    @app.get("/api/tracks/{track_id}/audio")
    def preview(track_id: str):
        track = get_track(track_id, app.state.db_path)
        if not track or not Path(track["audio_path"]).exists():
            raise HTTPException(404, "Track audio was not found")
        media_type = mimetypes.guess_type(track["audio_path"])[0] or "application/octet-stream"
        return FileResponse(track["audio_path"], media_type=media_type, filename=Path(track["audio_path"]).name)

    @app.delete("/api/tracks/{track_id}")
    def remove_track(track_id: str):
        if not delete_track(track_id, app.state.db_path):
            raise HTTPException(404, "Track was not found")
        return {"deleted": track_id}

    @app.post("/api/import")
    async def import_track(
        file: UploadFile = File(...),
        title: str = Form(...),
        artist: str = Form(...),
        license_name: str = Form("User supplied"),
        license_url: str = Form(""),
        source_page: str = Form(""),
        attribution: str = Form(""),
        collection: str = Form("local"),
    ):
        if not title.strip() or not artist.strip():
            raise HTTPException(422, "Title and artist are required")
        data = await read_upload(file)
        try:
            track = import_audio(data, title=title, artist=artist, license_name=license_name,
                                 license_url=license_url, source_page=source_page, attribution=attribution,
                                 collection=collection,
                                 source_name=file.filename or "upload.audio", db_path=app.state.db_path,
                                 audio_dir=Path(app.state.db_path).parent / "audio")
            return {"track": {**public_track(track), "duplicate": track.get("duplicate", False)}}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise HTTPException(409, "That audio file is already indexed") from exc
            raise

    @app.post("/api/recognize")
    async def recognize(file: UploadFile = File(...)):
        data = await read_upload(file)
        started = perf_counter()
        try:
            samples = decode_audio(data)
            if not 2 * SAMPLE_RATE <= samples.size <= 900 * SAMPLE_RATE:
                raise HTTPException(422, "Audio must be between 2 seconds and 15 minutes")
            result = recognize_samples(samples, app.state.db_path)
            result["latency_ms"] = round((perf_counter() - started) * 1000, 1)
            return public_recognition(result)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/sample")
    def try_sample(track_id: str | None = None, collection: str | None = None):
        started = perf_counter()
        tracks = list_tracks(db_path=app.state.db_path, collection=collection)
        if not collection and not track_id:
            licensed = [track for track in tracks if track.get("collection") == "real-world-licensed"]
            tracks = licensed or tracks
        if not tracks:
            raise HTTPException(409, "Prepare the music library before trying a sample")
        track = next((item for item in tracks if item["id"] == track_id), tracks[0]) if track_id else tracks[0]
        samples = decode_audio(track["audio_path"])
        clip_seconds = min(5.0, len(samples) / SAMPLE_RATE)
        start = max(0.0, min((len(samples) / SAMPLE_RATE - clip_seconds) * 0.37, 16.37))
        clip = samples[int(start * SAMPLE_RATE) : int((start + clip_seconds) * SAMPLE_RATE)]
        result = recognize_samples(clip, app.state.db_path)
        result["latency_ms"] = round((perf_counter() - started) * 1000, 1)
        return {"source_track": {"id": track["id"], "title": track["title"], "collection": track.get("collection")},
                "query_start_seconds": start, **public_recognition(result)}

    @app.post("/api/inspect")
    async def inspect_upload(file: UploadFile = File(...)):
        data = await read_upload(file)
        try:
            samples = decode_audio(data)
            result = inspect_samples(samples, app.state.db_path)
            result["match"] = public_recognition(result["match"])
            return result
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/inspect/{track_id}")
    def inspect_track(track_id: str, start_seconds: float = 0.0, duration_seconds: float = 8.0):
        track = get_track(track_id, app.state.db_path)
        if not track:
            raise HTTPException(404, "Track was not found")
        samples = decode_audio(track["audio_path"])
        start = max(0, int(start_seconds * SAMPLE_RATE))
        end = min(samples.size, start + int(duration_seconds * SAMPLE_RATE))
        if end - start < 2 * SAMPLE_RATE:
            raise HTTPException(422, "Inspection excerpt must contain at least 2 seconds")
        result = inspect_samples(samples[start:end], app.state.db_path)
        result["match"] = public_recognition(result["match"])
        return result

    @app.post("/api/evaluation/run")
    def evaluate(dataset: str = "generated"):
        if dataset not in V11_DATASETS:
            raise HTTPException(422, f"Unknown dataset. Choose one of: {', '.join(V11_DATASETS)}")
        try:
            return run_dataset_evaluation(Path(app.state.db_path), dataset)
        except FileNotFoundError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/evaluation/results")
    def evaluation_results(dataset: str = "generated"):
        if dataset not in V11_DATASETS:
            raise HTTPException(422, f"Unknown dataset. Choose one of: {', '.join(V11_DATASETS)}")
        summary = V11_RESULT_DIR / f"summary-{dataset}.json"
        if not summary.exists():
            return {"ready": False}
        return {"ready": True, **__import__("json").loads(summary.read_text())}

    @app.get("/api/evaluation/results.csv")
    def evaluation_csv(dataset: str = "generated"):
        if dataset not in V11_DATASETS:
            raise HTTPException(422, f"Unknown dataset. Choose one of: {', '.join(V11_DATASETS)}")
        file = V11_RESULT_DIR / f"results-{dataset}.csv"
        if not file.exists():
            raise HTTPException(404, "Run an evaluation before exporting results")
        return FileResponse(file, media_type="text/csv", filename=f"soundmatch-{dataset}-benchmark.csv")

    return app


app = create_app()
