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

uvicorn app.api:app --app-dir backend --reload
```

In a second terminal, run the frontend:

```bash
npm --prefix frontend run dev
```

Open <http://127.0.0.1:5173>. The FastAPI docs are at <http://127.0.0.1:8000/docs>.

For a different machine, pass its local playlist folder to `--directory`. `--reset` clears project audio, the database and evaluation output; it does not remove the source folder. Omit `--reset` to add files and rely on SHA-256 duplicate prevention.

## App features

- Recognize a microphone recording or uploaded audio file; inspect a live waveform and link to a YouTube title/artist search.
- Browse, search, preview, import, and delete indexed tracks.
- View the actual waveform, spectrogram, detected peaks, fingerprint pairs, and offset-vote histogram.
- Rerun seeded evaluation experiments in the UI and export query-level CSV.

## Rebuild and evaluate

```bash
python3 backend/scripts/prepare_playlist.py \
  --directory "/Users/minhkha/Downloads/SoundMatch-playlist-mp3" --reset
python3 backend/scripts/evaluate_v1_1.py --dataset playlist
```

Evaluation removes ten deterministically selected playlist tracks from a temporary index to use as unknown songs. The other 23 are known songs. The application database retains all 33. Threshold calibration and final queries use separate seeded excerpts. The benchmark includes 2/3/5/10-second duration variants, 32/64/128 kbps MP3 variants, 0/10/20 dB Gaussian noise, unknown rejection, time-offset voting versus hash overlap, latency, timestamp error, and SQLite index size. Noise and MP3 clips are synthesized from the supplied audio; they are not field captures. Full details and defense notes are in [`docs/algorithm.md`](docs/algorithm.md).

## Measured results

Latest evaluation uses seed `529232` for calibration and `609232` for final query positions. Calibration chose 64 votes, 8% query coverage, and a 50% lead over the runner-up (37/46 known and 39/40 unknown calibration excerpts correct/rejected).

| Measurement | Result |
| --- | ---: |
| Playlist tracks imported | 33 / 33 |
| Indexed tracks in evaluation split | 23 |
| Playlist unknown tracks held out | 10 |
| Clean known recognition, 23-track split | 15 / 23 (65.2%) |
| Unknown false-accept rate | 1 / 10 (10%); rejection 9 / 10 (90%) |
| Full-library known recognition, 5-second excerpts | 24 / 33 (72.7%) |
| Mean latency, split index, decoded 5-second queries | 70.3 ms |
| Mean latency, full 33-track index | 127.0 ms |
| Alternative offset timestamp error, median / mean / p95 | 0.006 / 0.614 / 2.746 s |
| Winning-offset timestamp error, median / mean | 0.007 / 9.735 s |
| Full-library timestamp error, median / mean | 0.008 / 0.387 s |
| Time-offset voting top-1 accuracy before rejection | 22 / 23 (95.7%) |
| Hash-overlap top-1 accuracy before rejection | 21 / 23 (91.3%) |
| Full application SQLite index | 237,793,280 bytes (226.8 MiB) |

The clean split run combines 23 known and 10 unknown queries (24/33 correctly identified or rejected overall). For each condition below, the first figure is known IDs correct and the second is unknown songs rejected:

| Condition | Known correct | Unknown rejected |
| --- | ---: | ---: |
| 2 seconds | 14 / 23 | 10 / 10 |
| 3 seconds | 18 / 23 | 9 / 10 |
| 5 seconds | 15 / 23 | 9 / 10 |
| 10 seconds | 11 / 23 | 10 / 10 |
| MP3 32 kbps | 17 / 23 | 9 / 10 |
| MP3 64 kbps | 18 / 23 | 10 / 10 |
| MP3 128 kbps | 18 / 23 | 10 / 10 |
| Gaussian noise 0 dB SNR | 1 / 23 | 10 / 10 |
| Gaussian noise 10 dB SNR | 11 / 23 | 9 / 10 |
| Gaussian noise 20 dB SNR | 14 / 23 | 8 / 10 |

The app's recognition threshold is tuned for the reduced split index. The 33-track known score is a separate measure with that same threshold. The offset comparison ranks the top song before the reject cutoff, so it can score higher than accepted recognition.

Targets remain targets, not guarantees: at least 90% clean accuracy, at least 90% unknown rejection, timestamp error below one second where practical, latency below two seconds, and 50 tracks. This playlist contains 33 tracks. Unknown rejection is measured on ten held-out songs from the same playlist, so the sample is small and not independent of its source collection.

## Validation

```bash
(cd backend && python3 -m pytest -q)
(cd frontend && npm run build)
```

The generated JSON summary, thresholds, and query CSV stay under ignored `backend/data/evaluation/`. The import report stays under `backend/data/import_reports/`.

## Limitations

- The provided playlist's licensing was not verified. Keep the source files local unless their owner or license allows redistribution.
- The evaluated library has 33 tracks and uses only ten same-playlist unknown recordings.
- Microphone recognition depends on recording conditions; synthesized noise does not replace a physical speaker-to-microphone evaluation.
- A YouTube search link is generated from title and artist; the app does not use a YouTube API key or verify a particular video.
