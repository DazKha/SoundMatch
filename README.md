# SoundMatch

SoundMatch is a local music recognition app for CS232 Multimedia Computing at UIT. The Python engine uses spectral landmarks and time-offset voting in SQLite. The React app provides recognition, playlist preview, a Signal Inspector, and an Evaluation Lab. Only the YouTube search link needs internet access after setup.

## Run locally

Requires Python 3.11+, Node.js 20+, FFmpeg and FFprobe. From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
python -m uvicorn app.api:app --app-dir backend
```

In another terminal, run `npm --prefix frontend run dev` and open <http://127.0.0.1:5173>. For demo instructions in Vietnamese, see [docs/DEMO.md](docs/DEMO.md).

## Prepare the library

On a fresh installation, import the supplied playlist:

```bash
python backend/scripts/prepare_playlist.py \
  --directory "/Users/minhkha/Downloads/SoundMatch-playlist-mp3"
```

Use your local path to that playlist. The app derives missing metadata from file names and skips duplicate bytes by SHA-256. The 33 recordings are labeled **User supplied (not verified)**. The playlist is the only prepared audio source. Audio, databases, benchmarks and demo excerpts stay under ignored `backend/data/` paths. Separate local unknown files may be submitted as queries.

For an existing index built before the recognition update, stop the backend and rebuild a separate database. The command below keeps the original database and indexed audio intact:

```bash
python backend/scripts/rebuild_fingerprints.py \
  --output backend/data/soundmatch-rebuilt.sqlite3
cp backend/data/soundmatch.sqlite3 backend/data/soundmatch-original.sqlite3
mv backend/data/soundmatch-rebuilt.sqlite3 backend/data/soundmatch.sqlite3
```

The app checks the fingerprint version before matching. `prepare_playlist.py --reset` replaces local indexed audio and the database and clears generated benchmark summaries and thresholds for that database directory. Back up the index before a reset. Original microphone recordings remain under `backend/data/evaluation/`.

## Release measurements

On the 33-track index, the release correctly accepted all 33 held-out clean 12-second excerpts and rejected all 16 separate unknown excerpts. The baseline correctly accepted 19 of those clean excerpts. The release recognized all five fresh speaker-to-microphone clips on the tested MacBook, compared with three accepted by the baseline on those same recordings. Four of five older microphone captures still fail. Keep the local file fallback ready for a different room or device.

## Validate and reproduce

```bash
python -m pip install pytest httpx
(cd backend && ../.venv/bin/python -m pytest -q)
npm --prefix frontend run build
python backend/scripts/evaluate_v1_1.py --dataset playlist
python backend/scripts/benchmark_demo.py
python backend/scripts/diagnose_audio.py backend/data/evaluation/mic-failure.webm --duration-seconds 12
```

The Evaluation Lab runs the 23-track split experiment and exports its CSV. Ten tracks from the supplied playlist are held out of that experimental index. The Lab writes its own split cutoff file and the 33-track recognition engine keeps its calibrated cutoffs.

Use `calibrate_full_index.py` with separate `--calibration-unknown-file` and `--final-unknown-file` arguments, repeated once per recording. Use `--output-dir backend/data/experiments/calibration` for candidate runs. Use `--development-mic FILE "TRACK TITLE"` for previously seen recordings. The final test uses separate clean positions and different unknown songs. See [docs/algorithm.md](docs/algorithm.md) for the algorithm, results, and microphone validation.
