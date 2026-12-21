# SoundMatch

SoundMatch is a local-first music recognition project for CS232 Multimedia Computing at UIT. It records or uploads a short clip, generates time-frequency fingerprints, searches a SQLite index, and shows the signal features used to make the match.

## Dataset and licensing

The chart reference is a dated list of 50 unique songs: the top 25 of the Billboard Hot 100 for the week of 2026-12-19, followed by the highest-ranking distinct songs in the Official UK Singles Chart for 2026-12-18 through 2026-12-24. See [`chart_manifest.json`](backend/data/real_world/chart_manifest.json) and its [Billboard](https://ca.billboard.com/charts/hot-100/2026-12-19) and [Official Charts](https://www.officialcharts.com/charts/singles-chart/20261218/7501/) source pages. The chart manifest records titles, artists, ranks, metadata, and audio status separately. **None of the 50 commercial recordings has verified, authorized audio in this project (0/50).** The chart list is not an indexed music library.

The licensed real-artist fallback is a separate collection of 20 Kevin MacLeod recordings downloaded from Incompetech and indexed after FFmpeg decoding. Ten different recordings are downloaded as unknown-song holdouts and are kept outside the index. Each track’s official page, direct audio URL, CC BY 4.0 license, attribution, duration, and SHA-256 are pinned in [`licensed_artist_manifest.json`](backend/data/real_world/licensed_artist_manifest.json). For example, the official page for [Monkeys Spinning Monkeys](https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1400011) shows its [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).

The original 50-track Keynata Commons collection remains the generated benchmark set. Its files and the generated unknown holdout are prepared by script and are not committed. The local Music folder contained 209 supported files during source investigation, but their provenance and permissions were not verified, so they were not indexed or copied into this project.

All downloaded audio, imported files, SQLite databases, calibrated thresholds, and query-level results stay under ignored `backend/data/` paths. Manifests and preparation scripts are committed; audio and generated databases are not.

## Requirements

- Python 3.10 or newer
- FFmpeg and FFprobe on `PATH`
- Node.js 20 or newer and npm

The backend uses FFmpeg for audio decoding and resampling, NumPy/SciPy for signal processing, FastAPI for the local API, and SQLite for the index. Librosa is not needed by this implementation.

## Prepare and run

From the repository root:

```bash
python3 -m pip install -r backend/requirements.txt
python3 backend/scripts/prepare_library.py
python3 backend/scripts/prepare_real_world.py
python3 backend/scripts/evaluate.py
```

The first preparation command downloads and indexes the 50 generated benchmark tracks and downloads their separate generated holdout. The second verifies the pinned hashes, decodes and indexes 20 licensed artist tracks, and downloads 10 unindexed real-world holdouts. Evaluation calibrates and reports generated, licensed real-world, and combined datasets separately. Its seeded CSV and JSON output goes under ignored `backend/data/evaluation/v1.1/`.

Start the API and frontend in separate terminals:

```bash
uvicorn app.api:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5173>. FastAPI docs are at <http://127.0.0.1:8000/docs>. The Evaluation Lab can rerun one selected dataset; the CLI can do the same with `python3 backend/scripts/evaluate_v1_1.py --dataset real-world-licensed` (also accepts `generated`, `combined`, or `all`).

## Import a local music directory

The batch importer reads title, artist, album, and date tags with FFprobe. When tags are missing, it parses `Artist - Title.ext` filenames. It supports MP3, M4A, AAC, WAV, and FLAC and copies the original format without transcoding.

Import all supported local files:

```bash
python3 backend/scripts/import_directory.py --directory /path/to/music --collection local
```

Match only files against the 50-song chart manifest:

```bash
python3 backend/scripts/import_directory.py --directory /path/to/music --collection popular
```

The `popular` mode reports imported matches, duplicates, unmatched files, errors, and chart songs still missing audio. Chart metadata does not verify a file’s license; imported local audio is recorded as “User supplied (not verified).” Reports are written under ignored `backend/data/import_reports/`. Repeating an import does not create duplicate audio hashes or fingerprint records.

## Tests and production build

```bash
cd backend
python3 -m pytest -q
cd ../frontend
npm ci
npm run build
```

Backend tests cover fingerprint determinism, unaligned excerpts, unknown rejection, collection-aware API output, import deduplication, preview, signal inspection, and deletion. Results and known environment limitations are listed under the benchmark and demonstration sections below.

## V1.1 benchmark results

The final seeded run uses seed `529232` for calibration and `609232` for final query positions. Final positions are kept separate from calibration positions. Each dataset has 10 distinct licensed real-world unknown recordings plus one generated unknown holdout. The clean table uses one 5-second excerpt per indexed track and one excerpt per unknown recording. Offset error is measured for correctly identified known tracks. The alternative error uses the nearest supported offset for repeated sections; top-1 error uses the winning offset only.

| Indexed dataset | Tracks / fingerprints | SQLite index | Clean known IDs | Licensed unknowns rejected | Generated holdout | Mean query latency | Top-1 error mean / median | Alternative error median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Generated | 50 / 2,287,464 | 175.5 MiB | 42/50 (84%) | 10/10 (100%) | 1/1 | 76.3 ms | 1.470 / 0.007 s | 0.006 / 0.013 s |
| Licensed real-world | 20 / 1,510,392 | 134.3 MiB | 17/20 (85%) | 9/10 (90%) | 1/1 | 64.0 ms | 0.745 / 0.006 s | 0.006 / 5.684 s |
| Combined | 70 / 3,797,856 | 328.1 MiB | 51/70 (72.9%) | 9/10 (90%) | 1/1 | 110.7 ms | 0.150 / 0.005 s | 0.005 / 0.013 s |

The unknown false-accept rate on licensed recordings is 0/10 for the generated-only index, 1/10 for the licensed index, and 1/10 for the combined index. In the licensed and combined runs, *Oppressive Gloom* was accepted as *At Rest*. The generated holdout was rejected in all three runs. The generated-only and licensed-only index sizes were measured after `VACUUM`; the combined size is the live 70-track SQLite database. Mean recognition latency is measured on already-decoded samples and excludes audio-file decode time.

| Condition | Generated known / unknown | Licensed known / unknown | Combined known / unknown |
| --- | ---: | ---: | ---: |
| 2-second excerpt | 22/50 · 11/11 | 13/20 · 11/11 | 24/70 · 11/11 |
| 3-second excerpt | 39/50 · 11/11 | 19/20 · 11/11 | 37/70 · 11/11 |
| 5-second excerpt | 42/50 · 11/11 | 17/20 · 10/11 | 51/70 · 10/11 |
| 10-second excerpt | 40/50 · 8/11 | 15/20 · 10/11 | 44/70 · 10/11 |
| MP3 32 kbit/s | 43/50 · 11/11 | 18/20 · 10/11 | 42/70 · 10/11 |
| MP3 64 kbit/s | 45/50 · 11/11 | 16/20 · 10/11 | 46/70 · 10/11 |
| MP3 128 kbit/s | 45/50 · 11/11 | 16/20 · 10/11 | 46/70 · 10/11 |
| Gaussian noise, 0 dB SNR | 3/50 · 11/11 | 1/20 · 11/11 | 2/70 · 11/11 |
| Gaussian noise, 10 dB SNR | 26/50 · 10/11 | 7/20 · 11/11 | 20/70 · 10/11 |
| Gaussian noise, 20 dB SNR | 39/50 · 11/11 | 9/20 · 9/11 | 33/70 · 10/11 |

Each cell is `known correct / known queries · unknown rejected / 11`. The unknown group is the 10 real-world recordings plus the generated holdout. Noise and MP3 conditions are synthesized deterministically from fixed query positions; they are not field recordings. At 0 dB SNR, noise RMS equals signal RMS.

Raw hash overlap versus calibrated time-offset voting on the same clean known query set:

| Dataset | Shared-hash overlap top ID | Time-offset voting |
| --- | ---: | ---: |
| Generated | 40/50 (80%) | 42/50 (84%) |
| Licensed real-world | 15/20 (75%) | 17/20 (85%) |
| Combined | 40/70 (57.1%) | 51/70 (72.9%) |

The 50-track generated V1.0 benchmark previously measured 87/100 clean queries. The V1.1 one-query-per-track result uses a different split and is not a direct improvement claim. Review of the final combined CSV shows all 19 missed known excerpts were rejected as unknown; none was returned as a wrong known track. One licensed unknown, *Oppressive Gloom*, was falsely accepted as *At Rest*. Fingerprint generation parameters remain unchanged; V1.1 adds collection metadata and calibrates rejection thresholds on separate excerpts. The strict combined cutoff reaches 90% rejection on licensed unknowns but leaves known-song accuracy below the 90% target. These small, narrow datasets should not be read as commercial-catalog performance.

## Demonstration workflow

1. On **Recognize**, click **Try sample** to send a real excerpt from the indexed licensed collection through the matcher.
2. Upload an audio file to test recognition. The result shows the title, artist, timestamp, votes, coverage, latency, attribution, and YouTube search link.
3. Open **Music library** to search or filter by collection, preview audio, import a track, and delete a test import.
4. Open **Signal inspector**, choose a track and excerpt, and inspect the waveform, spectrogram, spectral peaks, constellation pairs, and offset-vote histogram.
5. Open **Evaluation lab**, select generated, licensed real-world, or combined, rerun the seeded experiment, and export its query-level CSV.

The app was also walked through in local Chromium with Playwright at a 1440×1100 viewport. The browser successfully used **Try a sample**, recognized the uploaded WAV excerpt as *Airport Lounge*, recorded the same licensed excerpt through MediaRecorder using Chromium's test audio device, and rendered the title-and-artist YouTube search link. During recording, the live waveform canvas drew non-empty audio data. The walkthrough also verified collection filtering, preview playback (fetched only after pressing Play), local import and deletion, all five Signal Inspector panels, combined Evaluation Lab results, and CSV download. It reported no browser page errors. This walkthrough caught and fixed a microphone stop-button hit-area issue and prevented the library from fetching every audio file's metadata on load.

The test audio device is not a physical microphone, and it does not validate room acoustics or the browser's real permission prompt. To finish that manual device check, open the app locally, click **Start listening**, grant microphone access if prompted, play one of the indexed licensed tracks through a nearby speaker, and confirm the recognized title.

## Scope and limitations

- No audio for the 50 chart songs is available in the committed project. Reaching the popular-chart target requires authorized local audio files; `--collection popular` is the batch-import path.
- The licensed fallback comes from one artist and contains 20 indexed recordings. It is real music, but it is not a representative commercial catalog.
- On the combined index, the current conservative cutoff recognizes 51/70 clean known clips and rejects 9/10 licensed unknown clips. The clean-known target is not met; the false-accept target is met on this small holdout only.
- Very short clips and strong background noise produce fewer stable fingerprints. Repeated sections can produce several plausible timestamps.
- User-supplied local audio is not redistributed by the project. License information should be recorded accurately when importing it.
- The YouTube integration only creates a title-and-artist search link. No YouTube API key is required.
- Recognition history, AI tagging, authentication, and remote infrastructure are out of scope.
