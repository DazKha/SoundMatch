# SoundMatch

SoundMatch is a small, local-first music recognition and discovery application for CS232 Multimedia Computing at UIT. It records or accepts short audio, makes time-frequency fingerprints, searches a SQLite index, and explains the match with a signal inspector and a reproducible evaluation lab.

## Data and licensing

The checked-in JSON manifest pins 50 downloadable MP3 URLs and one separately held-out evaluation song to a Keynata Commons repository commit. Keynata Commons dedicates generated tracks to [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/); its [project page](https://carf-coder.github.io/keynata-commons/) describes the catalog and composition process. These are actual audio tracks, but they are rule-generated examples rather than a representative commercial music catalog. That keeps the starter library manageable, legally clear, and reproducible. SoundMatch does not call an external recognition service.

The manifest records each title, artist label, source ID, pinned download URL, source page, license, and expected SHA-256. Preparation checks the hash before indexing and refuses repeated source IDs or duplicate audio hashes. The holdout track is downloaded for unknown-song experiments but is never indexed. Manual imports are recorded as user supplied unless the user enters license information.

Downloaded audio, the SQLite database, calibrated thresholds, and benchmark outputs live under `backend/data/` and are ignored by Git. `backend/data/manifest.json` and `backend/data/evaluation_manifest.json` contain the reproducible inputs.

## Requirements

- Python 3.10 or newer with NumPy, SciPy, FastAPI, Uvicorn, and `python-multipart`
- FFmpeg available on `PATH`
- Node.js 20 or newer and npm
- Network access for the first data preparation step

Librosa is not used. FFmpeg handles format decoding and resampling; NumPy and SciPy handle the signal processing. SQLite is included with Python.

## Setup and run

From the repository root:

```bash
python3 -m pip install -r backend/requirements.txt
python3 backend/scripts/prepare_library.py
```

Preparation downloads and indexes fifty tracks, verifies their pinned SHA-256 hashes, and downloads the unindexed unknown-song holdout. The full indexing run took about two minutes on the development machine.

Run the seeded calibration and evaluation once. It writes calibrated thresholds and real query-level results under the ignored `backend/data/evaluation/` folder:

```bash
python3 backend/scripts/evaluate.py
```

Start the API and frontend in separate terminals:

```bash
uvicorn app.api:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. The API docs are at <http://127.0.0.1:8000/docs>. To evaluate again, use the Evaluation Lab page or run `python3 backend/scripts/evaluate.py`.

## Tests and build

After preparing the library:

```bash
cd backend
python3 -m pytest -q
cd ../frontend
npm run build
```

The backend suite covers deterministic fingerprint generation, ten random and frame-unaligned five-second excerpts, timestamp alternatives, silence, a separate unindexed song, generated speech when macOS `say` is available, synthetic environmental noise, and API recognition/import/duplicate/preview/delete flows. Result: 16 passed with one Starlette/httpx deprecation warning. The API can record actual microphone audio in the browser. A speaker-to-microphone round trip remains unverified: this host listed its built-in microphone, but an FFmpeg capture stalled before producing a file, and browser control was unavailable during this validation session.

## Current benchmark

The following measurements were produced by `python3 backend/scripts/evaluate.py` on the 50-track index. The seed fixed both the calibration split (`529232`) and a separate final evaluation split (`609232`). Thresholds were selected on the calibration split and then held fixed for the final split.

| Experiment | Result |
| --- | ---: |
| Final clean identification | 87 / 100 (87%) |
| Final unknown-song rejection | 4 / 4 (100%); 0 / 4 false accepts |
| Calibration known clips | 90 / 101 correct |
| Calibration unknown clips | 8 / 8 rejected (held-out song, synthetic ambient noise, and speech) |
| Five-second clean excerpt condition | 87 / 100 known IDs and 4 / 4 unknown decisions correct |
| Durations 2, 3, 5, and 10 seconds | 5 / 5 correct at each tested duration |
| MP3 re-encode at 64 kbit/s | 85 / 100 correct |
| Added Gaussian noise at 0 dB SNR | 11 / 100 known IDs correct (11%) |
| Synthetic ambient noise rejection | 1 / 1 |
| Generated speech rejection | 1 / 1 |
| Hash-overlap baseline | 78 / 100 correct |
| Time-offset voting | 87 / 100 correct |
| Mean recognition processing latency | 83.7 ms |
| Timestamp error | mean 0.0079 s, median 0.0060 s, p95 0.013 s |
| Indexed tracks / fingerprints | 50 / 2,287,464 |
| Audio files / SQLite index | 134.6 MB / 194.6 MB |

The timestamp metric uses the nearest supported offset when repeated musical sections produce several plausible positions; SoundMatch returns these alternatives and flags ambiguity. The clean and unknown rates use 100 known five-second excerpts and four excerpts from a separate held-out song. The unknown sample is small. The benchmark corpus consists of generated tracks, so the percentages do not establish performance on a general music catalog. The 0 dB noise result shows that strong noise can prevent a match. The clean recognition result falls short of the 90% target; the four unknown clips meet the 90% rejection target, but that sample is too small to claim broad reliability.

A live API check recognized one five-second stereo WAV upload in 459.8 ms including FFmpeg decode, fingerprint generation, and matching. The 83.7 ms benchmark mean measures recognition processing on already-decoded queries.

## Demonstration workflow

1. Open **Recognize** and click **Try sample**. SoundMatch submits a real five-second excerpt from the indexed library to the same fingerprint matcher used for uploads.
2. Review the identified track, vote count, confidence coverage, timestamp, source attribution, and YouTube search link.
3. Upload a different excerpt or record from a nearby speaker to try an end-to-end query.
4. Open **Music library** to search, preview, import, or delete tracks.
5. Open **Signal inspector**, select a track and excerpt position, then inspect its waveform, spectrogram, peaks, constellation pairs, and offset-vote histogram.
6. Open **Evaluation lab**, rerun the seeded experiments, compare offset voting with hash overlap, and export the query-level CSV.

## Scope and limitations

- The corpus contains 50 indexed CC0 generated tracks and one held-out generated track, not popular/commercial songs. The manifest can be extended with individually verified CC0 files.
- Peak matching is sensitive to large amounts of background noise, short or low-energy clips, and audio that overlaps another indexed track.
- Repeated sections can yield several valid time offsets. These are shown instead of hidden.
- Browser microphone access requires a user grant and a supported browser. No microphone prompt or physical speaker test was possible during this validation session.
- The UI provides a YouTube search URL only. No YouTube API key or metadata integration is used.
- Recognition history and AI genre tagging are intentionally absent.
