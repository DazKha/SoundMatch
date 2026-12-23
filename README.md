# SoundMatch

SoundMatch is a local-first music recognition and discovery app for CS232 Multimedia Computing at UIT. It indexes audio with a simplified Shazam-style fingerprint engine implemented in Python and displays recognition, signal analysis, and benchmark results in a React application.

## Audio source and data handling

The current local library was rebuilt from the 33 MP3 files in `/Users/minhkha/Downloads/SoundMatch-playlist-mp3`. The app derives missing artist/title metadata from the filenames. This playlist is the only prepared audio source in this project. Its license and redistribution permissions have not been verified, so the app records the files as **User supplied (not verified)**.

The original playlist stays in Downloads. The reset command copies its audio under `backend/data/audio/imports/`, replaces the SQLite database, clears old evaluation output, and fingerprints the copied files. Audio, the database, import reports, thresholds, and evaluation files are ignored by Git and are not committed. Do not push the audio or generated database.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer
- FFmpeg available as `ffmpeg` and `ffprobe`

## Setup and run

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend install

python3 backend/scripts/prepare_playlist.py \
  --directory "/Users/minhkha/Downloads/SoundMatch-playlist-mp3" --reset
python3 backend/scripts/evaluate_v1_1.py --dataset playlist
python3 backend/scripts/calibrate_full_index.py \
  --calibration-unknown-file "/path/to/calibration-unknown-1.mp3" \
  --calibration-unknown-file "/path/to/calibration-unknown-2.mp3" \
  --final-unknown-file "/path/to/separate-final-unknown-1.mp3" \
  --final-unknown-file "/path/to/separate-final-unknown-2.mp3"

uvicorn app.api:app --app-dir backend --reload
```

In a second terminal, run the frontend:

```bash
npm --prefix frontend run dev
```

Open <http://127.0.0.1:5173>. The FastAPI docs are at <http://127.0.0.1:8000/docs>.

For a different machine, pass its local playlist folder to `--directory`. `--reset` clears project audio, the database and evaluation output; it does not remove the source folder. Omit `--reset` to add files and rely on SHA-256 duplicate prevention.

## App features

- Recognize a microphone recording or uploaded audio file; inspect a live waveform, download the exact microphone blob sent to the API, and link to a YouTube title/artist search.
- Browse, search, preview, import, and delete indexed tracks.
- View the actual waveform, spectrogram, detected peaks, fingerprint pairs, and offset-vote histogram.
- Rerun seeded evaluation experiments in the UI and export query-level CSV.

## Rebuild and evaluate

```bash
python3 backend/scripts/prepare_playlist.py \
  --directory "/Users/minhkha/Downloads/SoundMatch-playlist-mp3" --reset
python3 backend/scripts/evaluate_v1_1.py --dataset playlist
```

`evaluate_v1_1.py` is a diagnostic for the older 23-track split: ten playlist tracks are absent from its temporary index and serve as same-playlist unknowns. Its split-specific cutoffs are written to `thresholds-playlist-split.json`; they do not replace the deployed cutoffs. `calibrate_full_index.py` requires the full 33-track app index, calibrates with separate unknown recordings, and tests on different unknown recordings. Unknown files are query-only and are never imported. The benchmark also includes 2/3/5/10-second durations, MP3 encoding, Gaussian noise, timestamp error, and index size. Noise and re-encoding are synthesized playlist clips, not microphone captures. Full details are in [`docs/algorithm.md`](docs/algorithm.md).

To inspect a microphone failure, place the original browser recording at `backend/data/evaluation/mic-failure.webm` (or keep its existing extension) and run:

```bash
python3 backend/scripts/diagnose_audio.py backend/data/evaluation/mic-failure.webm
```

FFmpeg reads WebM/Opus directly; no WAV conversion is needed. The command analyzes the first ten seconds by default and prints the detected peak count, waveform and spectrogram summaries, five strongest candidates, indexed file paths and hashes, offset clusters, votes, distinct supporting query fingerprints, top-versus-runner-up margins, and each acceptance check. Use `--start-seconds` and `--duration-seconds 12` to inspect a 12-second capture.

## Measured results

The app uses a 33-track full-index calibration with 12-second queries. Coverage is the distinct query fingerprints supporting the winning offset cluster divided by all query fingerprints. Candidate rank and margin use distinct support; raw votes break ties and provide a separate minimum floor. The current cutoffs are 32 votes, 5% distinct coverage, and a 59% distinct-support margin. Calibration used four separated excerpts from each indexed song (132 known) and four excerpts from each of 16 unknown recordings (64 unknown). The final set used a different excerpt from each known track and one excerpt from each of 16 other unknown recordings. Per-query scores are in ignored `backend/data/evaluation/scores-full-index.csv`.

| 12-second full-index result | Raw-vote rule before | Distinct-support rule after |
| --- | ---: | ---: |
| Index tracks | 33 | 33 |
| Final known top-1 ranking | 30 / 33 | 32 / 33 |
| Correct known accepts | 17 / 33 | 19 / 33 |
| Wrong known accepts | 0 / 33 | 0 / 33 |
| Rejected known songs | 16 / 33 | 14 / 33 |
| Accepted unknown songs | 6 / 16 | 0 / 16 |
| Rejected unknown songs | 10 / 16 | 16 / 16 |

Calibration selected the final cutoff from 132 known and 64 unknown queries. It accepted 66 correct known queries, no wrong known queries, and 3 unknown queries (3 of 16 unknown recordings). On the held-out final set the selected rule accepted 19 known clips and zero unknowns. The older 5-second benchmark had 21/33 correct known accepts and 1/16 accepted unknowns; it uses a different query duration and is not directly comparable to this 12-second evaluation.

The reported browser recording is now saved at `backend/data/evaluation/mic-failure.webm`. FFprobe reports 11.699 seconds of mono Opus at 48 kHz. The application decodes 11.76 seconds and extracts 4,233 fingerprints from 875 peaks. The indexed “Thinking Out Loud” MP3 exists at `backend/data/audio/imports/local-6347021a9257.mp3` and is byte-identical to the supplied playlist file (SHA-256 `fe42d88170425ffabbbf757860153d300c01f495eaf82b5933eb1bdc36bf3cc1`).

A clean 12-second excerpt from the indexed “Thinking Out Loud” file reproduces the ranking error under raw votes. “Something Just Like This” has 746 votes and 312 distinct supports (8.4% distinct coverage); “Thinking Out Loud” has 520 votes and 498 distinct supports (13.4%). Vote-based coverage says 20.1% and 14.0%, respectively, because a query fingerprint can match multiple reference fingerprints. The new ranking puts “Thinking Out Loud” first. Its distinct-support margin is 37.3%, below the calibrated 59% cutoff, so the clean opening is rejected. Clean excerpts at 60 and 120 seconds rank correctly but also fail the margin at 54.3% and 54.7%. Calibration showed that lowering the margin enough to accept them admits more unknown excerpts.

The exact mic recording ranks “Something Just Like This” first (1,259 votes, 559 distinct supports, 13.2% coverage, offset +20.991 s). “Girls Like You ft. Cardi B” is second (605 votes, 354 supports). “Thinking Out Loud” ranks fourth; its strongest cluster has 249 supports at +204.127 s, and another has 144 supports at +8.916 s. The top candidate passes the 32-vote and 5%-coverage checks but its 36.7% lead fails the 59% cutoff, so it is rejected. Lowering the margin to 36% would accept the wrong song.

For comparison, the clean indexed excerpt at 0 s has 3,647 fingerprints and 766 peaks; it ranks “Thinking Out Loud” first with 452 supports but is also rejected because its lead is 31.6%. The clean excerpt at +8.916 s has 3,319 fingerprints and 684 peaks and is accepted as “Thinking Out Loud” with 1,074 supports, 1,128 votes, and a 63.7% lead. The mic file has only 144 supports in that same +8.916 s cluster. Its much lower 180–500 Hz magnitude (0.00164 versus 0.00389 in the clean excerpt) and extra detected peaks indicate a changed capture spectrum. The exact-hash offset is evidence for audio from the indexed version, making a different version less likely but not ruling it out. The weak support and shifted strongest cluster point to capture-chain distortion/noise and segment alignment; the margin rule is correctly preventing a false accept.

Across the four earlier 12-second speaker-to-microphone captures and this supplied file, top-1 was correct for 0/5, correct known accepts were 0/5, wrong known accepts were 0/5, and all 5/5 were rejected. No unknown microphone recordings are available. A same-playlist 12-second check against a temporary 23-track index ranked 22/23 indexed clean clips correctly; the deployed 32/5%/59% rule accepted 13/23 correctly, accepted 0/23 incorrectly, and rejected 10/23. It rejected all 10/10 held-out playlist clips as unknown. These are small, separate diagnostic sets, not a substitute for the saved 33-track full-index benchmark.

The seeded `evaluate_v1_1.py --dataset playlist` run also completed: its 23-track split calibrated 64 votes, 4% coverage, and a 50% margin from 46 known and 40 held-out excerpts. On its separate 5-second final excerpts, it accepted 19/23 known clips correctly, accepted 0/23 known clips incorrectly, rejected 4/23 known clips, and falsely accepted 1/10 held-out playlist clips. These split-specific cutoffs do not replace the deployed full-index thresholds.

A prototype allowing query fingerprint bins to match within ±1 FFT bin ranked the supplied mic clip as “Thinking Out Loud,” but its lead shrank to 1.3%. Under the unchanged cutoff it accepted 0/23 clean known clips (versus 13/23 with exact hashes) and still rejected all 10 held-out clips. This tolerance was not deployed: it restores this one ranking without providing a usable confidence margin. The browser now also requests `autoGainControl: false`, alongside disabled echo cancellation and noise suppression, for future captures. The saved files above predate that setting; no fresh capture under the new setting has been measured, so it is not claimed to fix this recording.

The API accepts and decodes MediaRecorder WebM/Opus files directly. The download control saves the exact blob sent to the API. Re-run `python3 backend/scripts/diagnose_audio.py backend/data/evaluation/mic-failure.webm --duration-seconds 12` to inspect the saved failure and its acceptance checks.

The 23-track split diagnostic remains separate and is not used to choose full-index thresholds. Synthetic noise and re-encoding results are not physical microphone tests. The playlist license status remains unverified.

## Validation

```bash
(cd backend && python3 -m pytest -q)
(cd frontend && npm run build)
```

The generated JSON summaries, active thresholds, split-only thresholds, and query CSV stay under ignored `backend/data/evaluation/`. The import report stays under `backend/data/import_reports/`. The calibration and final unknown recordings used in the measured run were query-only; they were not copied into the index or committed.

## Limitations

- The provided playlist's licensing was not verified. Keep the source files local unless their owner or license allows redistribution.
- The evaluated library has 33 tracks. The 12-second rule accepts 19/33 known final clips, has no wrong known accepts, and accepts 0/16 held-out unknown recordings.
- The exact failed recording is available and its top candidate is wrong; all five available speaker-to-microphone captures are rejected. The new browser gain-control setting has not been checked with a fresh capture.
- A YouTube search link is generated from title and artist; the app does not use a YouTube API key or verify a particular video.
