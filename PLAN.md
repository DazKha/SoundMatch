# SoundMatch implementation plan and progress

Status: implementation complete for the local MVP; browser-driven visual inspection and the physical speaker-to-microphone round trip remain unverified. The computer-use browser host was unavailable, and direct microphone capture stalled before creating a recording.

## Architecture

One FastAPI process handles audio decoding, fingerprinting, matching, and SQLite operations. FFmpeg converts accepted audio to mono 11,025 Hz float samples; NumPy/SciPy implement the STFT and local peak operations; SoundMatch code pairs peaks, packs deterministic hashes, and votes on SQLite hash matches and time offsets. One Vite React client provides Recognize, Music Library, Signal Inspector, and Evaluation Lab views.

The original Incompetech download could not be reached from the local shell/browser reader. The implementation uses a curated, pinned [Keynata Commons](https://carf-coder.github.io/keynata-commons/) CC0 manifest instead. The ten-track engine pilot passed correctness checks before the manifest was expanded to 50 indexed tracks. One additional track is kept out of the index for unknown-song checks.

## Milestones and evidence

1. **Data and environment preparation — complete.** Kept the existing Python environment; no Librosa installation. Python 3.13.5, Node 22.14, npm 10.9, FFmpeg 9.1, NumPy, SciPy, FastAPI, pytest, and Uvicorn are available. `backend/data/manifest.json` contains 50 pinned MP3 URLs with source IDs, source pages, CC0 license details, and published SHA-256 values. `prepare_library.py` verifies every hash, downloads 50 unique tracks, prevents repeated source IDs and audio hashes, and fetches one unindexed holdout. Evidence: database contains 50 tracks and 2,287,464 fingerprint rows; audio is 134,645,093 bytes; SQLite file is 194,564,096 bytes. Generated audio and database files are ignored by Git.

2. **Recognition engine and correctness validation — complete.** Implemented FFmpeg decoding, mono conversion, normalization, SciPy STFT, local peak detection, bounded anchor-target pairs, deterministic packed hashes, SQLite indexing, offset-cluster voting, confidence thresholding, and timestamp alternatives. The test suite includes random non-hop-aligned excerpts, silence, held-out music, generated macOS speech, and synthetic environmental noise. The full 50-track benchmark reports 87/100 clean IDs and 4/4 unknown excerpts rejected; the clean 90% target is not met. Mean recognition processing time is 83.7 ms. Strong noise lowers recognition sharply.

3. **FastAPI backend — complete.** Implemented health, recognition upload, library search/stats, preview, import, duplicate handling, delete, sample recognition, signal inspection, benchmark execution, and CSV export routes. API integration coverage exercises recognition, sample matching, inspector output, preview, duplicate import, and deletion. Evidence: all 16 backend tests pass after data preparation.

4. **React application — implemented; browser check pending.** Added dark-first responsive React/TypeScript views, Tailwind, MediaRecorder capture with Web Audio waveform, upload/audio review, real-engine “Try a sample”, library search/import/delete/preview, signal charts, evaluation summary and CSV download. Evidence: `npm run build` succeeds. The browser automation host returned unavailable, so visual inspection could not be completed. The built-in microphone is listed by macOS, but direct FFmpeg capture stalled before writing a recording; physical speaker-to-microphone recognition remains unverified.

5. **Evaluation and technical visualization — complete.** Signal Inspector draws actual API waveform, spectrogram, detected peaks, fingerprint pairs, and offset clusters. Evaluation uses distinct calibration and final clips with fixed seeds, tunes vote/coverage/margin cutoffs, and exports per-query CSV. Most recent measured results:

   - Calibration: 90/101 known excerpts correct; 8/8 unknown examples rejected.
   - Final clean: 87/100 known IDs correct; 4/4 held-out song excerpts rejected.
   - Duration: 5/5 correct at each of 2, 3, 5, and 10 seconds.
   - MP3 at 64 kbit/s: 85/100 correct; 0 dB Gaussian noise: 11/100 correct.
   - Synthetic ambient rejection and generated speech rejection: 1/1 each.
   - Hash overlap: 78/100; offset voting: 87/100.
   - Timestamp error (nearest supported offset where repeated sections are ambiguous): mean 0.0079 s, median 0.0060 s, p95 0.013 s.
   - Mean recognition processing time: 83.7 ms.

6. **End-to-end validation and polish — partial.** The backend suite passes, the frontend production bundle builds, the real 50-track index exists locally, and FastAPI TestClient verifies the main application workflows. Full visual/browser interaction and speaker-to-microphone validation remain pending because this session’s browser host was unavailable. README and algorithm documentation include actual benchmark values and limitations.

## Remaining validation gaps

- Manually inspect the app in Chrome or another browser and grant microphone permission to run a physical speaker-to-microphone test. The direct FFmpeg capture attempt stalled before creating a file.
- Clean recognition accuracy is 87% on the seeded 100-clip set, below the 90% target. Unknown rejection is 100% on only four final excerpts; larger and more varied evaluation sets are needed before drawing a reliable conclusion.
- The 0 dB noise condition only identifies 11/100 clips.
- All starter and evaluation music is generated CC0 audio, not a diverse commercial-song catalog. Results do not represent general Shazam-like performance.
