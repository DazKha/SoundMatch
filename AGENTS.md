# SoundMatch engineering instructions

## Priorities

Correctness > simplicity > usability > visual polish. This is a local university project, not a production platform.

## Rules

- Use the user supplied playlist folder as the only prepared audio source. Do not restore generated, downloaded, or other sample tracks.
- Keep user audio, SQLite databases, caches, and evaluation output under ignored `backend/data/` paths. Never commit audio or generated databases.
- The playlist's license status is unverified. Preserve that label in the library and reports; do not claim an open license.
- Keep the recognition engine independently implemented. Do not call third-party music recognition services.
- Follow `PLAN.md`; keep the architecture small and readable.
- Run backend tests and the frontend production build after meaningful changes.
- Report measured evaluation values honestly. Never fill in guessed results.
- Do not add authentication, workers, model training, or unrelated product features.

## Definition of done

The playlist reset/import completes without errors or duplicates, recognition and evaluation use only its indexed audio, backend tests pass, the frontend production build succeeds, and the docs state the measured results and limitations.
