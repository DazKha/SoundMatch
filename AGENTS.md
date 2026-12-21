# SoundMatch engineering notes

- Keep the app local-first: React/Vite, FastAPI, FFmpeg, NumPy/SciPy, and SQLite.
- Keep generated benchmark tracks, licensed downloads, local imports, SQLite files, and evaluation output under ignored `backend/data/` paths. Commit manifests and scripts only.
- Preserve existing audio bytes on import. FFmpeg decodes/resamples; do not add a recognition API or a second fingerprint engine.
- Record collection, source, and license status accurately. A chart entry is not indexed until audio has been decoded and fingerprinted.
- For changes, use `cd backend && python3 -m pytest -q` and `cd frontend && npm run build`.
- Do not add authentication, remote workers, model training, or production infrastructure to this course project.
