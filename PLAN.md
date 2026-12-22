# SoundMatch implementation plan

Status: playlist rebuild, benchmark, backend tests, frontend build, and local API checks complete. Audio stays local and Git-ignored.

## Milestones and completion gates

1. **Data and environment preparation — complete.** Use `/Users/minhkha/Downloads/SoundMatch-playlist-mp3` as the only prepared audio source; reset the old project audio, database, and evaluation output; parse metadata; prevent duplicate bytes by SHA-256. Gate: all supported source audio files import without errors, all indexed records say `local`, and no old audio remains. Result: 33 MP3 files imported, zero duplicates, zero errors, 2,803,053 fingerprints.
2. **Recognition engine and correctness validation — complete.** Preserve deterministic STFT peak pairing, SQLite hash lookup, time-offset voting, timestamp alternatives, and unknown rejection. Gate: the 23/10 held-out protocol uses separate calibration and final excerpts and records known accuracy, unknown false acceptance, timestamp error, and latency. Result: 15/23 known split clips correct (65.2%), 9/10 unknowns rejected (90%), 0.006 s median alternative timestamp error (2.746 s p95), and 70.3 ms mean decoded-query latency. On the full 33-track index, 24/33 clean 5-second clips were correct (72.7%), with 127.0 ms mean latency. The clean known accuracy target is unmet.
3. **FastAPI backend — complete.** Serve the local library, recognition, import/delete/preview, signal inspection, and playlist evaluation/CSV routes. Gate: API tests exercise primary routes and playlist track records. Result: 20 backend tests passed; health, 33-track library, saved benchmark summary, and CSV routes returned successfully.
4. **React application — implementation complete.** Present the playlist in the dark consumer-facing application and show API-backed library/evaluation metrics. Gate: `npm run build` succeeds. Result: frontend production build passed after the playlist UI changes.
5. **Evaluation and technical visualization — complete.** Show real waveform, spectrogram, peaks, fingerprint pairs, and offset votes. Evaluate duration, MP3 bitrate, Gaussian noise, unknown rejection, hash overlap versus offset voting, latency, timestamp error, and index size. Gate: write reproducible JSON and CSV results and display them in the app. Result: playlist evaluation wrote `summary-playlist.json` and `results-playlist.csv`. Time-offset voting ranked 22/23 known queries correctly versus 21/23 for hash overlap. The full library SQLite index is 237,793,280 bytes.
6. **End-to-end validation and polish — complete for the playlist rebuild.** Gate: backend tests pass, frontend production build passes, the local API reads the rebuilt 33-track library, and the evaluation CSV can be exported. Result: all gates passed. A physical speaker-to-microphone check was not part of this refresh.

## Current limitations and blockers

- The playlist's license and redistribution permissions have not been verified. Audio is therefore local-only and excluded from Git.
- The supplied set contains 33 tracks, below the 50-track target.
- Unknown rejection is tested on ten tracks held out from the same playlist, not on an independent external source.
- The 90% clean known-song target was not met (65.2% on the 23-track split; 72.7% on all 33 tracks). The 90% unknown-rejection target was met on this ten-song sample.
- Alternative timestamp error has a 0.006 s median but a 2.746 s p95 because repeated/ambiguous sections can produce distant secondary offset clusters.

## Commands

```bash
python3 backend/scripts/prepare_playlist.py --directory "/Users/minhkha/Downloads/SoundMatch-playlist-mp3" --reset
python3 backend/scripts/evaluate_v1_1.py --dataset playlist
(cd backend && python3 -m pytest -q)
(cd frontend && npm run build)
```
