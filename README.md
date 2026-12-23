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

The reported first-12-seconds browser recording was not saved locally. The indexed “Thinking Out Loud” MP3 exists at `backend/data/audio/imports/local-6347021a9257.mp3` and is byte-identical to the supplied playlist file (SHA-256 `fe42d88170425ffabbbf757860153d300c01f495eaf82b5933eb1bdc36bf3cc1`). Both it and “Something Just Like This” are indexed.

A clean 12-second excerpt from the indexed “Thinking Out Loud” file reproduces the ranking error under raw votes. “Something Just Like This” has 746 votes and 312 distinct supports (8.4% distinct coverage); “Thinking Out Loud” has 520 votes and 498 distinct supports (13.4%). Vote-based coverage says 20.1% and 14.0%, respectively, because a query fingerprint can match multiple reference fingerprints. The new ranking puts “Thinking Out Loud” first. Its distinct-support margin is 37.3%, below the calibrated 59% cutoff, so the clean opening is rejected. Clean excerpts at 60 and 120 seconds rank correctly but also fail the margin at 54.3% and 54.7%. Calibration showed that lowering the margin enough to accept them admits more unknown excerpts.

Four physical 12-second WebM/Opus speaker-to-microphone tests used the built-in MacBook microphone: two “Thinking Out Loud” tests from 0 seconds, one from 60 seconds, and “Something Just Like This” from 0 seconds. After the change, top-1 was correct for 0/4, correct known accepts were 0/4, wrong known accepts were 0/4, and 4/4 known clips were rejected. No unknown microphone recordings were captured. The first “Thinking Out Loud” mic clip ranked “Sugar” with 133 votes, 113 distinct supports (2.4% coverage), and a 44.2% margin; the 5% support and 59% margin requirements reject it. Its 4,675 query fingerprints and 966 peaks contrast with 3,720 fingerprints and 780 peaks for the clean source. Against the expected “Thinking Out Loud” index, its strongest offset clusters had only 20, 19, 18, and 17 supports and none aligned near 0 seconds; the clean source had 498 at 0 seconds. The selected source was playing, but the mic capture did not preserve a usable matching fingerprint sequence.

The API accepted and decoded the actual MediaRecorder WebM/Opus files directly. Across the four mic blobs, post-change recognition latency ranged from 333 to 1,200 ms (median 404 ms; the first request took 1,200 ms). Earlier first-pass measurements on the same physical captures had a 1,039 ms median. Cache and server warm-up affect these timings, so this small run is not a controlled latency comparison. The download control saves the exact blob sent to the API. To inspect the original failure later, place it at `backend/data/evaluation/mic-failure.webm` and run `python3 backend/scripts/diagnose_audio.py backend/data/evaluation/mic-failure.webm --duration-seconds 12`.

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
- The exact failed user microphone recording was unavailable. Four fresh speaker-to-microphone recordings all ranked incorrectly and were rejected; the original capture is still needed to explain its exact margin and candidates.
- A YouTube search link is generated from title and artist; the app does not use a YouTube API key or verify a particular video.
