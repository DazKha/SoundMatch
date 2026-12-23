# SoundMatch implementation plan

Status: playlist rebuild, full-index 12-second calibration, distinct-support ranking, WebM/Opus microphone diagnostics, backend tests, frontend build, and local API checks complete. Audio stays local and Git-ignored.

## Milestones and completion gates

1. **Data and environment preparation — complete.** Use `/Users/minhkha/Downloads/SoundMatch-playlist-mp3` as the only prepared audio source; reset the old project audio, database, and evaluation output; parse metadata; prevent duplicate bytes by SHA-256. Gate: all supported source audio files import without errors, all indexed records say `local`, and no old audio remains. Result: 33 MP3 files imported, zero duplicates, zero errors, 2,803,053 fingerprints.
2. **Recognition engine and correctness validation — complete.** Preserve STFT peak pairing, SQLite hash lookup, time-offset voting, timestamp alternatives, and unknown rejection. Rank winning offset clusters and songs by distinct query fingerprint support, using votes as a tie-breaker; keep raw vote coverage diagnostic only. Full-index 12-second calibration used 132 known and 64 unknown excerpts and selected 32 votes, 5% distinct coverage, and a 59% distinct-support margin. On the separate final set, top-1 ranking improved from 30/33 to 32/33, correct known accepts from 17/33 to 19/33, wrong known accepts remained zero, and accepted unknowns fell from 6/16 to 0/16. Calibration accepted 66 correct known queries, no wrong known queries, and 3/64 unknown queries.
3. **FastAPI backend — complete.** Serve the local library, recognition, import/delete/preview, signal inspection, and playlist evaluation/CSV routes. Gate: API tests exercise primary routes and playlist track records. Result: 20 backend tests passed; health, 33-track library, saved benchmark summary, and CSV routes returned successfully.
4. **React application — implementation complete.** Present the playlist in the dark consumer-facing application and show API-backed library/evaluation metrics. Gate: `npm run build` succeeds. Result: frontend production build passed after the playlist UI changes.
5. **Evaluation and technical visualization — complete.** Show real waveform, spectrogram, peaks, fingerprint pairs, and offset votes. Evaluate duration, MP3 bitrate, Gaussian noise, unknown rejection, hash overlap versus offset voting, latency, timestamp error, and index size. Gate: write reproducible JSON and CSV results and display them in the app. Result: `summary-playlist.json` and `results-playlist.csv` retain the 23-track diagnostic. Its refreshed split cutoffs accept 20/23 3-second known clips and 16/23 10-second clips; longer queries create stronger runner-up clusters. The full app SQLite index is 237,830,144 bytes.
6. **End-to-end validation and polish — complete for the playlist rebuild.** Gate: backend tests pass, frontend production build passes, the local API reads the rebuilt 33-track library, and the evaluation CSV can be exported. Result: all gates passed. Four physical 12-second WebM/Opus speaker-to-microphone captures were made and diagnosed; all four were rejected, and none ranked the played source first.

## Current limitations and blockers

- The playlist's license and redistribution permissions have not been verified. Audio is therefore local-only and excluded from Git.
- The supplied set contains 33 tracks, below the 50-track target.
- Full-index unknown rejection uses 16 separate local recordings for final testing; the sample remains small and is not evidence for broad-catalog performance.
- The current 12-second cutoff accepts 19/33 known final excerpts, with zero wrong known accepts and zero false accepts among 16 held-out unknown recordings. Top-1 ranking is 32/33.
- The exact user microphone recording was not saved. The app now offers a download for the exact browser blob sent to the API; `backend/scripts/diagnose_audio.py` reads WebM/Opus directly.
- The fresh speaker-to-microphone tests were all rejected with incorrect top-1 results, showing that the microphone signal contained too little source-aligned fingerprint support. The exact user recording is still needed to verify its own scores.
- The refreshed split diagnostic has 0.006 s median and 0.926 s p95 alternative timestamp error; repeated/ambiguous sections still create secondary offset clusters.

## Commands

```bash
python3 backend/scripts/prepare_playlist.py --directory "/Users/minhkha/Downloads/SoundMatch-playlist-mp3" --reset
python3 backend/scripts/evaluate_v1_1.py --dataset playlist
python3 backend/scripts/calibrate_full_index.py --calibration-unknown-file /path/to/calibration-unknown.mp3 --final-unknown-file /path/to/separate-final-unknown.mp3
(cd backend && python3 scripts/diagnose_audio.py data/evaluation/mic-failure.webm)
(cd backend && python3 -m pytest -q)
(cd frontend && npm run build)
```
