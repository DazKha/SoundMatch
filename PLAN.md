# SoundMatch V1.1 plan and progress

Status: implementation and local Chromium walkthrough are complete on `codex/soundmatch-v1.1`. The isolated worktree is based on V1.0 commit `80eb666`. The remaining demonstration check is the physical speaker-to-microphone loop; the browser MediaRecorder path was exercised with a test audio device.

## Milestones and measurable gates

1. **Data and environment preparation — complete.** Keep 50 dated US/UK chart entries in a manifest with explicit audio status; verify the official source, license, download URL, and SHA-256 for every fallback audio file. Gate: all 50 chart entries are represented; only verified audio is indexed; 20 licensed fallback tracks plus 10 unindexed unknowns prepare reproducibly. Result: the 50 commercial chart recordings have no verified authorized audio (0/50); the separate licensed fallback has 20 indexed and 10 unknown tracks. Generated benchmark files, licensed downloads, databases, and query outputs are ignored by Git.
2. **Recognition engine and correctness validation — complete.** Preserve deterministic STFT peak-pair hashes, SQLite indexing, offset voting, timestamp alternatives, and unknown rejection. Gate: unit cases cover deterministic fingerprints, unaligned excerpts, silence, and unknown rejection; record clean accuracy, unknown rejection, and time error rather than assuming targets. Result: no second recognition engine was added. The refreshed combined V1.1 results are 51/70 clean IDs (72.9%), 9/10 licensed unknowns rejected, 110.7 ms mean decoded-query latency, and 0.005 s median alternative timestamp error. The 90% clean known-song target is unmet.
3. **FastAPI backend — complete.** Expose collection-aware library operations, import/delete/preview, sample recognition, signal inspection, and dataset-specific evaluation/CSV routes. Gate: backend tests exercise collection output, duplicate import, and primary routes; a real licensed WAV query matches through the local API. Result: health, stats, sample recognition, WAV upload, preview, and inspector routes were exercised. A 10-second `Airport Lounge` WAV excerpt matched in 711 ms through the browser upload workflow.
4. **React application — complete.** Keep the existing dark consumer-facing experience and expose collection filter/badges and generated/licensed/combined evaluation selection. Gate: production build succeeds and displayed values come from API data. Result: `npm run build` succeeds. A local Chromium/Playwright walkthrough inspected the 1440×1100 desktop view, found no page errors, and verified live library/evaluation values. It also caught and fixed an obstructed microphone stop button and eager audio-preview metadata requests.
5. **Evaluation and technical visualization — complete.** Visualize real waveform, spectrogram, peaks, fingerprint pairs, and offset votes. Benchmark durations, Gaussian noise, MP3 bitrates, unknown rejection, raw hash overlap vs offset voting, latency, timestamp error, and index size; export query rows as CSV. Gate: calibration and final query positions are separately seeded and each result is reproducible. Result: final JSON and CSV are generated for generated-only, licensed-only, and combined indexes; benchmark values are in README.md and docs/algorithm.md.
6. **End-to-end validation and polish — browser and local API workflows complete; physical acoustic loop pending.** Gate: backend tests pass, frontend production build passes, and the visible app completes upload, recording, sample, preview, import/delete, Signal Inspector, and Evaluation Lab workflows. Result: all listed UI flows passed in Chromium; the test audio device supplied a licensed excerpt to MediaRecorder, the app drew a live waveform, and it recognized `Airport Lounge`. The browser used a pre-granted test permission, so the real permission prompt and sound played through a physical speaker into a physical microphone remain unverified. To complete that device check, open `http://127.0.0.1:5173`, click **Start listening**, grant microphone access, play an indexed licensed recording nearby, and confirm its title.

## Current blockers and limits

- The chart manifest has 50 popular songs but 0/50 verified authorized audio files. The batch importer can add user-supplied files and report which chart entries remain missing; chart metadata alone does not prove an audio file's license.
- On this project's combined index, the clean known-query result (51/70) is below the 90% target. The licensed unknown set rejects 9/10 (90%), but it contains only ten unknown songs and one false accept.
- The physical speaker-to-microphone round trip and real browser permission prompt still need a manual check. The MediaRecorder flow itself matched a licensed track with a Chromium test audio device.
- The real-world licensed collection is 20 recordings from one artist. It is useful for an engineering pilot but is not representative of a commercial catalog.

## Reproducible validation commands

```bash
cd backend && python3 -m pytest -q
cd frontend && npm run build
```

To regenerate prepared indexes and benchmark data, see the dataset and startup commands in README.md. Audio, databases, and reports remain local under ignored `backend/data/` paths.
